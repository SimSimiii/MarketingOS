"""The process-owned and deterministic trust boundary for audience research."""

import hashlib
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.ai.base import ResearchTool
from app.knowledge.artifacts import Grounding
from app.market.audience_research import (
    AudienceProblem,
    AudienceResearch,
    AudienceResearcher,
    AudienceResearchError,
    BuyerPhrase,
    EvidenceReference,
    FetchedSource,
    FixedURLFetcher,
    LocatedSource,
    SourcedObservation,
    SourceTier,
    URLSafetyError,
    _ResearchDraft,
    bounded_sources,
    validate_public_url,
    verify_research,
)
from app.market.demand import AudienceSegment, DemandMap, SegmentKind
from app.market.store import MarketStore
from app.models.brand import Brand
from app.services import market_service
from app.services.market_service import JobStatus
from tests.market.conftest import ScriptedProvider


async def public_resolver(_host: str) -> list[str]:
    return ["93.184.216.34"]


@pytest.mark.asyncio
async def test_failed_source_paths_and_errors_survive_without_query_credentials(provider, session):
    provider.push("audience_research_locator", {"sources": [
        {"url": "https://failed.example/thread?token=secret#private", "tier": 1},
    ]})
    provider.push("audience_research_locator", {"sources": []})
    progress = []
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(503))) as client:
        researcher = AudienceResearcher(session, fetcher=FixedURLFetcher(client=client, resolver=public_resolver))
        with pytest.raises(AudienceResearchError, match="None of the located"):
            await researcher.research(segment(), on_progress=progress.append)
    log = "\n".join(progress)
    assert "https://failed.example/thread" in log and "503" in log
    assert "secret" not in log and "private" not in log
    assert not provider.tools_used_by("audience_research_synthesis")


@pytest.mark.asyncio
async def test_empty_fetch_recovers_once_on_other_hosts_with_the_same_quote_checks(provider, session):
    quote = "We write the warranty queue on paper before opening the workshop."
    provider.push("audience_research_locator", {"sources": [{"url": "https://blocked.example/thread", "tier": 1}]})
    provider.push("audience_research_locator", {"sources": [
        {"url": "https://sub.blocked.example/alternate", "tier": 1},
        {"url": "https://workshop.example/notes", "tier": 1},
    ]})
    provider.push("audience_research_synthesis", {"situation": {
        "text": "The operator writes the warranty queue before opening.",
        "evidence": [{"source_id": "S1", "quote": quote}],
    }})
    seen = []
    def handler(request):
        seen.append(request.url.host)
        return httpx.Response(200, text=("<p>" + quote + "</p><p>" + "The operator explains the working routine in detail. " * 5 + "</p>") if request.url.host == "workshop.example" else
                              "<title>Forum - Prove your humanity</title><p>" + "This public-looking page is an access check. " * 12 + "</p>",
                              headers={"content-type": "text/html"})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await AudienceResearcher(session, fetcher=FixedURLFetcher(client=client, resolver=public_resolver)).research(segment())
    assert seen == ["blocked.example", "workshop.example"]
    assert len(result.sources) == 1 and result.sources[0].final_url == "https://workshop.example/notes"
    assert result.situation.evidence[0].quote == quote
    assert any("unavailable URL" in item for item in result.interpretation_warnings)


@pytest.mark.asyncio
async def test_a_corpus_without_any_verified_observation_is_not_a_successful_research(provider, session):
    provider.push("audience_research_locator", {"sources": [{"url": "https://workshop.example/page", "tier": 1}]})
    provider.push("audience_research_synthesis", {})
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(
        200, text="<p>" + "An ordinary readable page with no relevant audience findings. " * 8 + "</p>",
        headers={"content-type": "text/html"},
    ))) as client:
        with pytest.raises(AudienceResearchError, match="no verified audience observations"):
            await AudienceResearcher(session, fetcher=FixedURLFetcher(client=client, resolver=public_resolver)).research(segment())


@pytest.mark.asyncio
async def test_manual_audience_research_keeps_adjacent_sources_without_reclassifying_the_buyer(provider, session):
    quote = "I spilled milk into the trunk carpet."
    provider.push("audience_research_locator", {"sources": [{"url": "https://driver.example/thread", "tier": 1}]})
    provider.push("audience_research_synthesis", {"problems": [{
        "statement": "A milk spill into trunk carpet caused a smell problem.",
        "evidence": [{"source_id": "S1", "quote": quote}],
    }]})
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(
        200, text=f"<p>{quote}</p><p>" + "The driver describes the condition of their trunk carpet. " * 7 + "</p>",
        headers={"content-type": "text/html"},
    ))) as client:
        result = await AudienceResearcher(
            session, fetcher=FixedURLFetcher(client=client, resolver=public_resolver),
            focused=True, service_area="Dallas service area",
        ).research(segment(name="Parents cleaning a removable child seat"), compact=True)
    assert result.problems == [] and result.situation is None
    assert result.sources[0].final_url == "https://driver.example/thread"
    assert any("local demand and reach are unverified" in note for note in result.interpretation_warnings)


def segment(**overrides: object) -> AudienceSegment:
    payload: dict = {
        "name": "Repair shops answering warranty requests",
        "kind": SegmentKind.ADJACENT,
        "who": "small repair shops answering warranty requests by hand in a shared inbox",
        "signals": ["warranty pages listing repair turnaround times"],
        "where": ["UK Repair Association member directory"],
    }
    payload.update(overrides)
    return AudienceSegment(**payload)


def fetched(url: str, tier: SourceTier, content: str) -> FetchedSource:
    return FetchedSource(
        requested_url=url,
        final_url=url,
        title="Source",
        tier=tier,
        fetched_at=datetime.now(UTC),
        content_hash=hashlib.sha256(content.encode()).hexdigest(),
        content=content,
    )


@pytest.mark.asyncio
async def test_locator_searches_but_synthesis_is_closed_over_successful_fetches(
    provider: ScriptedProvider, session
) -> None:
    good_quote = "We answer the same warranty questions every morning before opening."
    good_html = (
        f"<html><title>Repair forum</title><body><p>{good_quote} "
        "The thread continues with more detail about that routine.</p></body></html>"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "good.example":
            return httpx.Response(200, text=good_html, headers={"content-type": "text/html"})
        return httpx.Response(503, text="unavailable")

    provider.push(
        "audience_research_locator",
        {
            "sources": [
                {"url": "https://good.example/thread", "tier": 1},
                {"url": "https://failed.example/thread", "tier": 1},
            ]
        },
    )
    provider.push(
        "audience_research_synthesis",
        {
            "situation": {
                "text": "They clear repetitive warranty questions before opening.",
                "evidence": [{"source_id": "S1", "quote": good_quote}],
            }
        },
    )
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    researcher = AudienceResearcher(
        session,
        fetcher=FixedURLFetcher(client=client, resolver=public_resolver),
    )

    result = await researcher.research(
        segment(
            why_them="SECRET PRODUCT FIT",
            angle="SECRET CAMPAIGN ANGLE",
            objection="SECRET PRODUCT OBJECTION",
        )
    )
    await client.aclose()

    assert provider.tools_used_by("audience_research_locator") == [ResearchTool.WEB_SEARCH]
    assert provider.tools_used_by("audience_research_synthesis") == []
    synthesis = next(
        request for request in provider.requests if request.template == "audience_research_synthesis"
    )
    prompts = "\n".join(
        (request.system_prompt or "") + request.messages[0].content
        for request in provider.requests
    )
    assert "SECRET PRODUCT" not in prompts
    assert "SECRET CAMPAIGN" not in prompts
    assert good_quote in (synthesis.system_prompt or "")
    assert "unavailable" not in (synthesis.system_prompt or "")
    assert [source.final_url for source in result.sources] == ["https://good.example/thread"]


@pytest.mark.asyncio
async def test_fixed_url_fetcher_deduplicates_caps_does_not_crawl_and_isolates_failures() -> None:
    requested: list[str] = []
    body = (
        "<html><body><p>" + "Repair technicians describe their daily workflow here. " * 4
        + "</p><a href='https://linked.example/should-not-run'>next</a></body></html>"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        if request.url.host == "bad.example":
            return httpx.Response(500)
        return httpx.Response(200, text=body, headers={"content-type": "text/html"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    result = await FixedURLFetcher(
        client=client, resolver=public_resolver, max_urls=2
    ).fetch(
        [
            LocatedSource(url="https://good.example/post", tier=1),
            LocatedSource(url="https://good.example/post#comments", tier=1),
            LocatedSource(url="file:///etc/passwd", tier=1),
            LocatedSource(url="https://bad.example/post", tier=2),
            LocatedSource(url="https://over-cap.example/post", tier=2),
        ]
    )
    await client.aclose()

    assert len(result.sources) == 1
    assert len(result.failures) == 1
    assert requested == ["https://good.example/post", "https://bad.example/post"]
    assert all("linked.example" not in url and "over-cap" not in url for url in requested)


@pytest.mark.asyncio
async def test_unsafe_urls_are_rejected_before_http() -> None:
    async def private_resolver(_host: str) -> list[str]:
        return ["127.0.0.1"]

    with pytest.raises(URLSafetyError):
        await validate_public_url("http://localhost/admin", public_resolver)
    with pytest.raises(URLSafetyError):
        await validate_public_url("https://public-looking.example", private_resolver)
    assert bounded_sources([LocatedSource(url="javascript:alert(1)")]) == []


def test_verification_enforces_source_identity_tiers_language_and_domains() -> None:
    first = (
        "We answer the same warranty questions every morning. "
        "Calling it a ticket backlog makes it sound fancier than it is."
    )
    same_domain = "Every morning starts with the same warranty questions from customers."
    other_domain = "The same warranty questions take over the first hour of every day."
    behaviour = "The vacancy requires experience with shared inbox triage and warranty claims."
    interpretation = "Analysts infer that repair shops are becoming more software-aware."
    sources = [
        fetched("https://example.com/thread", SourceTier.BUYER_VOICE, first),
        fetched("https://www.example.com/review", SourceTier.BUYER_VOICE, same_domain),
        fetched("https://other.example/post", SourceTier.BUYER_VOICE, other_domain),
        fetched("https://jobs.example/vacancy", SourceTier.BEHAVIOURAL, behaviour),
        fetched("https://analyst.example/report", SourceTier.INTERPRETATION, interpretation),
    ]
    draft = _ResearchDraft(
        problems=[
            AudienceProblem(
                statement="Warranty questions repeatedly consume the start of the day.",
                evidence=[
                    EvidenceReference(source_id="S1", quote=first.split(". ")[0] + "."),
                    EvidenceReference(source_id="S2", quote=same_domain),
                    EvidenceReference(source_id="S3", quote=other_domain),
                ],
                cost="They lose 3 hours each morning.",
                cost_evidence=EvidenceReference(source_id="S1", quote=first),
            ),
            AudienceProblem(
                statement="A fabricated problem cites the wrong source.",
                evidence=[EvidenceReference(source_id="S2", quote=first)],
            ),
            AudienceProblem(
                statement="A job advert alone cannot ground a buyer problem.",
                evidence=[EvidenceReference(source_id="S4", quote=behaviour)],
            ),
        ],
        buyer_phrases=[
            BuyerPhrase(
                text="ticket backlog",
                evidence=EvidenceReference(source_id="S1", quote=first),
            ),
            BuyerPhrase(
                text="shared inbox triage",
                evidence=EvidenceReference(source_id="S4", quote=behaviour),
            ),
            BuyerPhrase(
                text="words the buyer never used",
                evidence=EvidenceReference(source_id="S1", quote=first),
            ),
        ],
        incumbent_behaviour=[
            SourcedObservation(text="They triage a shared inbox.", evidence=[
                EvidenceReference(source_id="S4", quote=behaviour)
            ])
        ],
        signals=[
            SourcedObservation(
                text="They appear more software-aware.",
                evidence=[EvidenceReference(source_id="S5", quote=interpretation)],
            ),
            SourcedObservation(
                text="Analysts interpret the hiring pattern as growing awareness.",
                evidence=[EvidenceReference(source_id="S5", quote=interpretation)],
                inference_basis="This is an analyst interpretation, not buyer testimony.",
            ),
        ],
        triggers=[
            SourcedObservation(
                text="They receive 40 warranty requests before changing tools.",
                evidence=[EvidenceReference(source_id="S4", quote=behaviour)],
            )
        ],
    )

    verified = verify_research(segment(), draft, sources)

    assert len(verified.problems) == 1
    assert verified.problems[0].id == "P1"
    assert verified.problems[0].grounding is Grounding.GROUNDED
    assert verified.problems[0].corroboration == 2
    assert verified.problems[0].cost == ""
    assert [phrase.text for phrase in verified.buyer_phrases] == ["ticket backlog"]
    assert verified.incumbent_behaviour[0].grounding is Grounding.GROUNDED
    assert [item.grounding for item in verified.signals] == [Grounding.INFERRED]
    assert verified.triggers == []
    assert verified.dropped_claims >= 6


def test_a_supported_numerical_cost_is_retained() -> None:
    quote = "We lose 3 hours every Monday answering repeat warranty questions."
    source = fetched("https://buyer.example/post", SourceTier.BUYER_VOICE, quote)
    reference = EvidenceReference(source_id="S1", quote=quote)
    draft = _ResearchDraft(
        problems=[
            AudienceProblem(
                statement="Repeat questions consume scheduled work time.",
                evidence=[reference],
                cost="3 hours every Monday",
                cost_evidence=reference,
            )
        ]
    )

    verified = verify_research(segment(), draft, [source])

    assert verified.problems[0].cost == "3 hours every Monday"


def test_current_method_and_advantage_belong_to_the_same_firsthand_account() -> None:
    use = "We track warranty cases in a spreadsheet."
    advantage = "The spreadsheet lets everyone review the case history."
    friction = "We spend Monday mornings copying the same rows into our inbox."
    other_use = "We use an AI assistant to summarise each case."
    sources = [
        fetched("https://buyer.example/method", SourceTier.BUYER_VOICE, f"{use} {advantage} {friction}"),
        fetched("https://another.example/method", SourceTier.BUYER_VOICE, other_use),
    ]
    base = {
        "statement": friction,
        "evidence": [{"source_id": "S1", "quote": friction}],
        "current_method": {
            "use": {"source_id": "S1", "quote": use},
            "advantage": {"source_id": "S1", "quote": advantage},
        },
    }
    wrong_source = {"source_id": "S2", "quote": other_use}
    draft = _ResearchDraft.model_validate({
        "problems": [
            base,
            {**base, "current_method": {**base["current_method"], "advantage": wrong_source}},
            {**base, "current_method": {"use": wrong_source}},
        ],
    })

    verified = verify_research(segment(), draft, sources)

    first, second, third = [problem.current_method for problem in verified.problems]
    assert first.use.quote == use and first.advantage.quote == advantage
    assert second.use.quote == use and second.advantage is None
    assert third is None
    assert verified.dropped_claims == 2


def test_problem_importance_requires_a_matching_firsthand_quote() -> None:
    quote = "We lose 3 hours every Monday answering repeat warranty questions."
    other_quote = "We paid for help to organise product photos before the next launch."
    source = fetched("https://buyer.example/post", SourceTier.BUYER_VOICE, quote)
    other_source = fetched("https://other.example/post", SourceTier.BUYER_VOICE, other_quote)
    reference = EvidenceReference(source_id="S1", quote=quote)
    draft = _ResearchDraft.model_validate({
        "problems": [{
            "statement": "Repeat warranty questions consume scheduled work time.",
            "evidence": [reference],
            "importance_signals": [
                {"kind": "impact", "observation": "The buyer loses 8 hours.", "evidence": reference},
                {"kind": "impact", "observation": "The buyer loses 3 hours.", "evidence": reference},
                {"kind": "recurrence", "observation": "The buyer deals with this every Monday.", "evidence": reference},
                {"kind": "urgency", "observation": "The buyer has a deadline.",
                 "evidence": {"source_id": "S1", "quote": "We had to solve this before Friday."}},
                {"kind": "seeking_solution", "observation": "A buyer paid for help.",
                 "evidence": {"source_id": "S2", "quote": other_quote}},
            ],
        }],
    })

    verified = verify_research(segment(), draft, [source, other_source])

    assert [(signal.kind, signal.observation) for signal in verified.problems[0].importance_signals] == [
        ("impact", "The buyer loses 3 hours."),
        ("recurrence", "The buyer deals with this every Monday."),
    ]
    assert verified.dropped_claims == 3


def database():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        brand = Brand(name="Helpdesk")
        session.add(brand)
        session.commit()
        session.refresh(brand)
        MarketStore(session).save_map(brand.id, DemandMap(segments=[segment()]))
        return engine, brand.id


@pytest.mark.asyncio
async def test_successful_background_refresh_appends_versions(monkeypatch) -> None:
    engine, brand_id = database()

    class SuccessfulResearcher:
        def __init__(self, _session, **_kwargs) -> None:
            pass

        async def research(self, chosen, *, on_progress=None) -> AudienceResearch:
            if on_progress:
                on_progress("verified")
            return AudienceResearch(
                audience_name=chosen.name,
                candidate_kind=str(chosen.kind),
            )

    monkeypatch.setattr(market_service, "AudienceResearcher", SuccessfulResearcher)
    for _ in range(2):
        await market_service._run_audience_research(
            brand_id,
            ScriptedProvider(),
            engine,
            JobStatus(kind="audience_research", brand_id=brand_id),
            segment=segment().name,
        )

    with Session(engine) as session:
        store = MarketStore(session)
        latest = store.latest_research_row(brand_id, segment().name)
        assert latest is not None and latest.version == 2
        assert [row.version for row in store.research_history(brand_id, segment().name)] == [
            2,
            1,
        ]


@pytest.mark.asyncio
async def test_total_fetch_failure_persists_nothing(monkeypatch) -> None:
    engine, brand_id = database()

    class FailingResearcher:
        def __init__(self, _session, **_kwargs) -> None:
            pass

        async def research(self, _chosen, *, on_progress=None):
            raise AudienceResearchError("None of the located sources could be fetched")

    monkeypatch.setattr(market_service, "AudienceResearcher", FailingResearcher)
    status = JobStatus(kind="audience_research", brand_id=brand_id)

    await market_service._run_audience_research(
        brand_id,
        ScriptedProvider(),
        engine,
        status,
        segment=segment().name,
    )

    with Session(engine) as session:
        assert MarketStore(session).latest_research_row(brand_id, segment().name) is None
    assert status.state == "failed"
    assert "None of the located sources" in status.error
