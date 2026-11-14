"""Community threads enter audience research as text this process read itself."""

import time

import httpx
import pytest

from app.knowledge.artifacts import Grounding
from app.market.audience_research import AudienceResearcher, FixedURLFetcher, SourceTier
from app.market.buyer_voice import (
    MAX_THREAD_CHARS,
    BuyerVoiceCollector,
    HackerNews,
    Reddit,
    bounded_queries,
)
from tests.market.test_audience_research import public_resolver, segment

QUOTE = "We retype every warranty claim from the inbox into a spreadsheet before lunch."
FILLER = " The rest of the comment explains the routine at the shop in some more detail." * 3


def hn_story(story: int, title: str = "Ask HN: how do repair shops track warranty claims?") -> dict:
    return {"objectID": str(story), "title": title, "story_text": "", "created_at_i": int(time.time()) - 86_400}


def hn_transport(threads: dict[int, list[str]], stories: list[dict] | None = None) -> httpx.MockTransport:
    """`threads` maps a story id to its comments; every story is offered unless `stories` says otherwise."""
    asked: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "hn.algolia.com"
        params = dict(request.url.params)
        asked.append(params)
        if params["tags"] == "story":
            return httpx.Response(200, json={"hits": stories if stories is not None else [hn_story(i) for i in threads]})
        story = int(params["tags"].removeprefix("comment,story_"))
        return httpx.Response(200, json={"hits": [{"comment_text": text} for text in threads[story]]})

    transport = httpx.MockTransport(handler)
    transport.asked = asked
    return transport


def test_queries_are_short_phrases_never_urls_or_operators() -> None:
    assert bounded_queries([
        "  warranty   claims spreadsheet ", "WARRANTY claims spreadsheet", "https://evil.example/x",
        "ab", 'site:reddit.com "repair shop"', "x" * 200, "one more", "and another", "over the cap",
    ]) == ["warranty claims spreadsheet", "site reddit.com repair shop", "one more", "and another"]


@pytest.mark.asyncio
async def test_hacker_news_reads_the_comments_of_threads_whose_title_matches() -> None:
    transport = hn_transport(
        {1: [f"<p>{QUOTE}</p><p>It&#x27;s tedious.{FILLER}</p>", "Same here, we gave up on the shared inbox." + FILLER],
         2: ["too short to be a voice"], 3: [QUOTE + FILLER]},
        stories=[hn_story(9, "Ask HN: Who is hiring? (May)"), hn_story(8, "A claim about something else"),
                 hn_story(1), hn_story(2), hn_story(3)],
    )
    async with httpx.AsyncClient(transport=transport) as client:
        found = await BuyerVoiceCollector([HackerNews()], client).collect(["warranty claims"])

    search = transport.asked[0]
    assert search["restrictSearchableAttributes"] == "title" and search["typoTolerance"] == "false"
    assert search["optionalWords"] == "warranty claims"
    # The recurring hiring thread and the title sharing one word are skipped,
    # the thin thread is dropped after reading, and two threads are opened per query.
    assert [call["tags"] for call in transport.asked[1:]] == ["comment,story_1", "comment,story_2"]
    assert [source.final_url for source in found.sources] == ["https://news.ycombinator.com/item?id=1"]
    source = found.sources[0]
    assert found.notes == []
    assert source.tier is SourceTier.BUYER_VOICE and source.venue == "Hacker News"
    assert source.published_date is not None and source.publication_date_basis == "venue_api"
    assert QUOTE in source.content and "It's tedious." in source.content and "<p>" not in source.content
    assert "gave up on the shared inbox" in source.content
    assert len(source.content) <= MAX_THREAD_CHARS


@pytest.mark.asyncio
async def test_reddit_reads_discussed_threads_with_an_application_token() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(f"{request.url.host}{request.url.path}")
        if request.url.path == "/api/v1/access_token":
            assert request.headers["authorization"].startswith("Basic ")
            return httpx.Response(200, json={"access_token": "app-token"})
        assert request.headers["authorization"] == "Bearer app-token"
        if request.url.path == "/search":
            return httpx.Response(200, json={"data": {"children": [
                {"data": {"id": "abc", "num_comments": 4, "subreddit": "smallbusiness", "title": "Warranty admin",
                          "permalink": "/r/smallbusiness/comments/abc/warranty_admin/",
                          "selftext": QUOTE + FILLER, "created_utc": time.time() - 86_400}},
                {"data": {"id": "nobody", "num_comments": 0, "title": "A headline", "selftext": ""}},
            ]}})
        return httpx.Response(200, json=[{}, {"data": {"children": [
            {"kind": "t1", "data": {"body": "We do the same and it costs us an hour a day."}},
            {"kind": "t1", "data": {"body": "[deleted]"}},
            {"kind": "more", "data": {}},
        ]}}])

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        found = await BuyerVoiceCollector([Reddit("id", "secret")], client).collect(["warranty admin", "repair inbox"])

    # One token for the whole pass, and the undiscussed link post is never opened.
    assert seen.count("www.reddit.com/api/v1/access_token") == 1
    assert "oauth.reddit.com/comments/nobody" not in seen
    assert [source.final_url for source in found.sources] == [
        "https://www.reddit.com/r/smallbusiness/comments/abc/warranty_admin/"
    ]
    content = found.sources[0].content
    assert content.startswith("r/smallbusiness: Warranty admin")
    assert QUOTE in content and "an hour a day" in content and "[deleted]" not in content


@pytest.mark.asyncio
async def test_one_venue_failing_is_reported_and_costs_nothing_else() -> None:
    class Down:
        name = "Down venue"

        async def search(self, client, query):
            raise httpx.HTTPStatusError("no", request=httpx.Request("GET", "https://down.example"),
                                        response=httpx.Response(429))

    async with httpx.AsyncClient(transport=hn_transport({7: [QUOTE + FILLER]})) as client:
        found = await BuyerVoiceCollector([Down(), HackerNews()], client).collect(["warranty claims"])

    assert found.notes == ["Down venue could not be searched (HTTP 429)"]
    assert [source.final_url for source in found.sources] == ["https://news.ycombinator.com/item?id=7"]


@pytest.mark.asyncio
async def test_a_thread_can_ground_a_problem_when_every_located_page_refused(provider, session) -> None:
    provider.push("audience_research_locator", {
        "sources": [{"url": "https://blocked.example/reviews", "tier": 1}],
        "queries": ["warranty claims spreadsheet"],
    })
    provider.push("audience_research_synthesis", {
        "problems": [{"statement": "Warranty claims are retyped by hand from the inbox.",
                      "evidence": [{"source_id": "S1", "quote": QUOTE}]}],
        "buyer_phrases": [{"text": "retype every warranty claim", "kind": "complaint",
                           "evidence": {"source_id": "S1", "quote": QUOTE}}],
    })
    progress: list[str] = []
    pages = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(403)))
    threads = httpx.AsyncClient(transport=hn_transport({1: [QUOTE + FILLER]}))
    try:
        result = await AudienceResearcher(
            session,
            fetcher=FixedURLFetcher(client=pages, resolver=public_resolver),
            collector=BuyerVoiceCollector([HackerNews()], threads),
        ).research(segment(), on_progress=progress.append)
    finally:
        await pages.aclose()
        await threads.aclose()

    # The refused page did not trigger a second locating call: a thread was read.
    assert len([r for r in provider.requests if r.template == "audience_research_locator"]) == 1
    assert [problem.grounding for problem in result.problems] == [Grounding.GROUNDED]
    assert [phrase.text for phrase in result.buyer_phrases] == ["retype every warranty claim"]
    assert result.sources[0].final_url == "https://news.ycombinator.com/item?id=1"
    assert any("Read 1 community thread(s)" in line for line in progress)
    assert any("Source coverage is partial" in warning for warning in result.interpretation_warnings)


@pytest.mark.asyncio
async def test_without_queries_no_venue_is_contacted(provider, session) -> None:
    provider.push("audience_research_locator", {"sources": [{"url": "https://good.example/thread", "tier": 1}]})
    provider.push("audience_research_synthesis", {"situation": {
        "text": "They retype warranty claims.", "evidence": [{"source_id": "S1", "quote": QUOTE}],
    }})

    def refuse(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"venue contacted without a query: {request.url}")

    pages = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda _: httpx.Response(200, text=f"<p>{QUOTE}{FILLER}</p>", headers={"content-type": "text/html"})))
    threads = httpx.AsyncClient(transport=httpx.MockTransport(refuse))
    try:
        result = await AudienceResearcher(
            session,
            fetcher=FixedURLFetcher(client=pages, resolver=public_resolver),
            collector=BuyerVoiceCollector([HackerNews()], threads),
        ).research(segment())
    finally:
        await pages.aclose()
        await threads.aclose()
    assert [source.final_url for source in result.sources] == ["https://good.example/thread"]
