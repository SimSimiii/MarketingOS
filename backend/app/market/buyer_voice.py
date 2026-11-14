"""Community threads where an audience speaks for itself, read through public APIs.

Audience research used to depend on a model proposing ten URLs and on those
pages agreeing to be fetched. The places where buyers actually talk refuse an
anonymous page fetch, so a run routinely ended with vendor pages and no
problem at all. A collector asks the venue's own search API instead and
returns what `FixedURLFetcher` returns: text this process read itself, which
the synthesis call may quote and `verify_research` checks verbatim.

Nothing here decides relevance. A thread is tier-one material because people
wrote it in the first person, not because it is about this audience; the
synthesis call still has to find a quotation that supports each finding.
"""

import hashlib
import html
import logging
import re
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Protocol

import httpx
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.public_http import PublicTransport
from app.market.audience_research import FetchedSource, SourceTier

logger = logging.getLogger("marketingos.market")

MAX_QUERIES = 4
MAX_VOICE_SOURCES = 6
#: Per thread. The synthesis corpus has one fixed budget shared by every
#: source, so a long thread must not crowd out the pages located by search.
MAX_THREAD_CHARS = 6_000
MAX_RESPONSE_BYTES = 2_000_000
_MIN_THREAD_CHARS = 200
_MIN_QUERY_CHARS = 4
_MAX_QUERY_CHARS = 80
_MAX_AGE = timedelta(days=3 * 365)
_TIMEOUT = 15.0
_USER_AGENT = "MarketingOS/1.0 (audience research)"
_TAG_RE = re.compile(r"<[^>]+>")
_BREAK_RE = re.compile(r"<\s*(?:p|br)\s*/?\s*>", re.IGNORECASE)


class VoiceCollection(BaseModel):
    sources: list[FetchedSource] = Field(default_factory=list)
    #: One line per venue that could not be read, safe to show the operator.
    notes: list[str] = Field(default_factory=list)


class Venue(Protocol):
    name: str

    async def search(self, client: httpx.AsyncClient, query: str) -> list[FetchedSource]: ...


def bounded_queries(queries: Sequence[str], limit: int = MAX_QUERIES) -> list[str]:
    """Search phrases only: short, deduplicated, and never a URL or an operator."""
    kept: list[str] = []
    seen: set[str] = set()
    for raw in queries:
        query = re.sub(r"\s+", " ", re.sub(r"[^\w\s'&+./-]", " ", raw or "")).strip()
        if not _MIN_QUERY_CHARS <= len(query) <= _MAX_QUERY_CHARS or "://" in raw:
            continue
        key = query.casefold()
        if key in seen:
            continue
        seen.add(key)
        kept.append(query)
        if len(kept) >= limit:
            break
    return kept


def _plain(markup: str) -> str:
    text = html.unescape(_TAG_RE.sub("", _BREAK_RE.sub("\n", markup or "")))
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n", text)).strip()


def _words(text: str) -> set[str]:
    # Enough folding for "webhook" to meet "webhooks"; not a stemmer.
    return {word.removesuffix("s") for word in re.findall(r"[^\W_]{3,}", text.casefold())}


def _shared_words(query: str, title: str) -> int:
    return len(_words(query) & _words(title))


def _thread(
    *, url: str, title: str, venue: str, posts: Sequence[str], published: date | None,
) -> FetchedSource | None:
    body = "\n\n".join(post for post in posts if post)
    content = (f"{title}\n\n{body}" if title else body)[:MAX_THREAD_CHARS].strip()
    if len(body) < _MIN_THREAD_CHARS:
        return None
    return FetchedSource(
        requested_url=url,
        final_url=url,
        title=title,
        tier=SourceTier.BUYER_VOICE,
        venue=venue,
        fetched_at=datetime.now(UTC),
        published_date=published,
        publication_date_basis="venue_api" if published else "unknown",
        content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
        content=content,
    )


async def _json(client: httpx.AsyncClient, method: str, url: str, **kwargs) -> dict | list:
    response = await client.request(method, url, **kwargs)
    response.raise_for_status()
    if len(response.content) > MAX_RESPONSE_BYTES:
        raise ValueError("Response exceeded the venue limit")
    return response.json()


class HackerNews:
    """Discussion threads from the public Algolia index; no account is involved.

    The query is matched against thread *titles* and the comments of the
    matching threads are then read. Matching it against comment text was
    measured first and returned noise: any long comment (a hiring post, a
    resume) contains two common words somewhere. Requiring every word in the
    title was measured second and found nothing for a model-written phrase,
    so a title qualifies when it carries at least two of the query's words.
    """

    name = "Hacker News"
    _URL = "https://hn.algolia.com/api/v1/search"
    _THREADS_PER_QUERY = 2
    _MIN_COMMENTS = 5
    _RECURRING = re.compile(r"who is hiring|who wants to be hired|freelancer\? seeking", re.IGNORECASE)

    async def search(self, client: httpx.AsyncClient, query: str) -> list[FetchedSource]:
        since = int((datetime.now(UTC) - _MAX_AGE).timestamp())
        found = await _json(client, "GET", self._URL, params={
            "query": query, "optionalWords": query, "tags": "story", "hitsPerPage": 10,
            "restrictSearchableAttributes": "title", "typoTolerance": "false",
            "numericFilters": f"created_at_i>{since},num_comments>={self._MIN_COMMENTS}",
        })
        stories = [
            hit for hit in (found.get("hits", []) if isinstance(found, dict) else [])
            if hit.get("objectID") and not self._RECURRING.search(hit.get("title") or "")
            and _shared_words(query, hit.get("title") or "") >= min(2, len(_words(query)))
        ]
        sources: list[FetchedSource] = []
        for story in stories[: self._THREADS_PER_QUERY]:
            thread = await _json(client, "GET", self._URL, params={
                "tags": f"comment,story_{story['objectID']}", "hitsPerPage": 40,
            })
            hits = thread.get("hits", []) if isinstance(thread, dict) else []
            posts = [_plain(story.get("story_text") or "")] + [_plain(hit.get("comment_text") or "") for hit in hits]
            stamp = story.get("created_at_i")
            source = _thread(
                url=f"https://news.ycombinator.com/item?id={story['objectID']}",
                title=story.get("title") or "", venue=self.name, posts=posts,
                published=datetime.fromtimestamp(int(stamp), UTC).date() if stamp else None,
            )
            if source is not None:
                sources.append(source)
        return sources


class Reddit:
    """Application-only OAuth against the official API.

    Reddit answers an anonymous search with 403, so this venue exists only
    when the operator registered an application and supplied its credentials.
    """

    name = "Reddit"
    _TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
    _API = "https://oauth.reddit.com"
    _THREADS_PER_QUERY = 3

    def __init__(self, client_id: str, client_secret: str) -> None:
        self._auth = (client_id, client_secret)
        self._token = ""

    async def search(self, client: httpx.AsyncClient, query: str) -> list[FetchedSource]:
        if not self._token:
            granted = await _json(client, "POST", self._TOKEN_URL, auth=self._auth,
                                  data={"grant_type": "client_credentials"})
            self._token = str(granted.get("access_token") or "") if isinstance(granted, dict) else ""
            if not self._token:
                raise ValueError("Reddit returned no access token")
        headers = {"Authorization": f"Bearer {self._token}"}
        listing = await _json(client, "GET", f"{self._API}/search", headers=headers, params={
            "q": query, "type": "link", "sort": "relevance", "t": "year", "limit": 10, "raw_json": 1,
        })
        posts = [child.get("data", {}) for child in _children(listing)]
        # A link post with no discussion is somebody's headline, not a voice.
        posts = [post for post in posts if post.get("id") and post.get("num_comments")]
        sources: list[FetchedSource] = []
        for post in posts[: self._THREADS_PER_QUERY]:
            thread = await _json(client, "GET", f"{self._API}/comments/{post['id']}", headers=headers,
                                 params={"limit": 25, "depth": 1, "sort": "top", "raw_json": 1})
            comments = _children(thread[1]) if isinstance(thread, list) and len(thread) > 1 else []
            texts = [(post.get("selftext") or "").strip()] + [
                (child.get("data", {}).get("body") or "").strip()
                for child in comments if child.get("kind") == "t1"
            ]
            texts = [text for text in texts if text and text not in {"[deleted]", "[removed]"}]
            created = post.get("created_utc")
            source = _thread(
                url=f"https://www.reddit.com{post.get('permalink') or '/comments/' + post['id']}",
                title=f"r/{post.get('subreddit', '')}: {post.get('title', '')}".strip(": "),
                venue=self.name, posts=texts,
                published=datetime.fromtimestamp(float(created), UTC).date() if created else None,
            )
            if source is not None:
                sources.append(source)
        return sources


def _children(listing: object) -> list[dict]:
    if not isinstance(listing, dict):
        return []
    return [child for child in listing.get("data", {}).get("children", []) if isinstance(child, dict)]


class BuyerVoiceCollector:
    """Run a few search phrases across every configured venue, isolating failures."""

    def __init__(
        self, venues: Sequence[Venue], client: httpx.AsyncClient | None = None,
        *, max_sources: int = MAX_VOICE_SOURCES,
    ) -> None:
        self._venues = list(venues)
        self._client = client
        self._max_sources = max_sources

    @property
    def venue_names(self) -> list[str]:
        return [venue.name for venue in self._venues]

    async def collect(self, queries: Sequence[str]) -> VoiceCollection:
        wanted = bounded_queries(queries)
        if not wanted or not self._venues:
            return VoiceCollection()
        if self._client is not None:
            return await self._collect(self._client, wanted)
        async with httpx.AsyncClient(
            transport=PublicTransport(), trust_env=False, follow_redirects=False,
            timeout=_TIMEOUT, headers={"User-Agent": _USER_AGENT},
        ) as client:
            return await self._collect(client, wanted)

    async def _collect(self, client: httpx.AsyncClient, queries: Sequence[str]) -> VoiceCollection:
        per_venue: list[list[FetchedSource]] = []
        notes: list[str] = []
        for venue in self._venues:
            found: dict[str, FetchedSource] = {}
            for query in queries:
                try:
                    for source in await venue.search(client, query):
                        found.setdefault(source.final_url, source)
                # One venue's outage, quota or changed payload must not cost
                # the pages and threads that were read successfully.
                except Exception as exc:  # noqa: BLE001 - deliberately isolated per venue
                    status = getattr(getattr(exc, "response", None), "status_code", None)
                    reason = f"HTTP {status}" if status else type(exc).__name__
                    logger.info("buyer voice: %s failed (%s)", venue.name, exc)
                    notes.append(f"{venue.name} could not be searched ({reason})")
                    break
            per_venue.append(list(found.values()))
        # Interleave so one talkative venue cannot take every slot.
        sources: list[FetchedSource] = []
        for index in range(max((len(items) for items in per_venue), default=0)):
            for items in per_venue:
                if index < len(items) and len(sources) < self._max_sources:
                    sources.append(items[index])
        return VoiceCollection(sources=sources, notes=notes)


def default_collector() -> BuyerVoiceCollector:
    settings = get_settings()
    venues: list[Venue] = [HackerNews()]
    if settings.reddit_client_id and settings.reddit_client_secret:
        venues.append(Reddit(settings.reddit_client_id, settings.reddit_client_secret))
    return BuyerVoiceCollector(venues)
