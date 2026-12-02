from datetime import UTC, datetime, timedelta

import pytest
from sqlmodel import Session, select

from app.ingestion.documents import RawDocument, SourceType
from app.ingestion.exceptions import LoaderError
from app.ingestion.loaders.site_crawler import SiteCrawler
from app.knowledge.store import ArtifactScope, ArtifactStore, fingerprint_documents
from app.models.brand import Brand
from app.models.knowledge_document import KnowledgeDocument
from app.services.knowledge_service import KnowledgeService


def test_clean_text_still_invalidates_legacy_extraction_cache():
    doc = KnowledgeDocument(source_type=SourceType.WEBSITE, source_url="https://example.test/",
                            title="Same words", content="Unchanged public content")
    legacy = fingerprint_documents([doc])
    doc.document_metadata = {"web_extraction_version": 2}
    assert fingerprint_documents([doc]) != legacy


@pytest.mark.asyncio
async def test_refresh_replaces_legacy_text_even_when_it_matches_an_older_version(engine, monkeypatch):
    with Session(engine) as db:
        brand = Brand(name="Source versions")
        db.add(brand)
        db.commit()
        old = KnowledgeDocument(brand_id=brand.id, source_type=SourceType.WEBSITE,
                                source_url="https://example.test/", title="Old", content="Current published offer.",
                                created_at=datetime.now(UTC) - timedelta(days=2))
        stale = KnowledgeDocument(brand_id=brand.id, source_type=SourceType.WEBSITE,
                                  source_url=old.source_url, title="Bad extraction", content="Inactive sale active.",
                                  created_at=datetime.now(UTC) - timedelta(days=1))
        db.add_all([old, stale])
        db.commit()
        store = ArtifactStore(db)
        scope = ArtifactScope(brand_id=brand.id)
        before = fingerprint_documents(store.source_documents(scope))

        async def crawl(self, url):
            return [RawDocument(content="Current published offer.", source=url, source_type=SourceType.WEBSITE,
                                fetched_at=datetime.now(UTC),
                                metadata={"web_extraction_version": 2})]

        monkeypatch.setattr(SiteCrawler, "crawl", crawl)
        assert await KnowledgeService(db).refresh_web_sources(scope) == []
        current = store.source_documents(scope)
        assert len(current) == 1 and current[0].content == "Current published offer."
        assert current[0].id not in {old.id, stale.id}
        assert fingerprint_documents(current) != before
        assert len(db.exec(select(KnowledgeDocument)).all()) == 3


@pytest.mark.asyncio
async def test_unavailable_legacy_page_cannot_supply_old_claims(engine, monkeypatch):
    with Session(engine) as db:
        brand = Brand(name="Unavailable old source")
        db.add(brand)
        db.commit()
        stale = KnowledgeDocument(brand_id=brand.id, source_type=SourceType.WEBSITE,
                                  source_url="https://example.test/", title="Old", content="Old commercial promise")
        supplied = KnowledgeDocument(brand_id=brand.id, source_type=SourceType.PLAIN_TEXT,
                                     title="Owner material", content="Current owner material")
        db.add_all([stale, supplied])
        db.commit()

        async def fail(self, url):
            raise LoaderError("Unavailable")

        monkeypatch.setattr(SiteCrawler, "crawl", fail)
        scope = ArtifactScope(brand_id=brand.id)
        assert await KnowledgeService(db).refresh_web_sources(scope) == [stale.source_url]
        assert [x.id for x in ArtifactStore(db).source_documents(scope)] == [supplied.id]
        assert db.get(KnowledgeDocument, stale.id).content == "Old commercial promise"


@pytest.mark.asyncio
async def test_identical_refreshed_pages_keep_their_own_origin_and_cannot_leave_legacy_claims(engine, monkeypatch):
    with Session(engine) as db:
        brand = Brand(name="Equal pages")
        db.add(brand)
        db.commit()
        urls = ["https://example.test/one", "https://example.test/two"]
        db.add_all([KnowledgeDocument(brand_id=brand.id, source_type=SourceType.WEBSITE,
                   source_url=url, title="Legacy", content="Inactive offer " + url) for url in urls])
        db.commit()

        async def crawl(self, url):
            return [RawDocument(content="Current identical public text.", source=url,
                    source_type=SourceType.WEBSITE, fetched_at=datetime.now(UTC),
                    metadata={"title": url, "web_extraction_version": 2})]

        monkeypatch.setattr(SiteCrawler, "crawl", crawl)
        scope = ArtifactScope(brand_id=brand.id)
        assert await KnowledgeService(db).refresh_web_sources(scope) == []
        current = ArtifactStore(db).source_documents(scope)
        assert {doc.source_url for doc in current} == set(urls)
        assert all(doc.content == "Current identical public text." for doc in current)
        assert all(doc.document_metadata["web_extraction_version"] == 2 for doc in current)
        assert all(doc.document_metadata["url"] == doc.source_url for doc in current)


@pytest.mark.asyncio
async def test_refresh_redirect_retires_the_old_url_without_deleting_history(engine, monkeypatch):
    with Session(engine) as db:
        brand = Brand(name="Moved source")
        db.add(brand)
        db.commit()
        old = KnowledgeDocument(brand_id=brand.id, source_type=SourceType.WEBSITE,
              source_url="https://example.test/old", title="Old", content="Old commercial promise")
        db.add(old)
        db.commit()

        async def crawl(self, url):
            return [RawDocument(content="Current public page", source="https://example.test/new",
                    source_type=SourceType.WEBSITE, fetched_at=datetime.now(UTC),
                    metadata={"web_extraction_version": 2})]

        monkeypatch.setattr(SiteCrawler, "crawl", crawl)
        scope = ArtifactScope(brand_id=brand.id)
        assert await KnowledgeService(db).refresh_web_sources(scope) == []
        [current] = ArtifactStore(db).source_documents(scope)
        assert current.source_url == "https://example.test/new"
        assert db.get(KnowledgeDocument, old.id).content == "Old commercial promise"

        async def unexpected(self, url):
            pytest.fail("A retired redirect must not be fetched on every campaign")

        monkeypatch.setattr(SiteCrawler, "crawl", unexpected)
        assert await KnowledgeService(db).refresh_web_sources(scope) == []


@pytest.mark.asyncio
async def test_refresh_reserves_the_bounded_renderer_for_homepage_and_missing_values(engine, monkeypatch):
    with Session(engine) as db:
        brand = Brand(name="Render budget")
        db.add(brand)
        db.commit()
        urls = ["https://example.test/", "https://example.test/product", "https://example.test/press"]
        for index, url in enumerate(urls):
            db.add(KnowledgeDocument(brand_id=brand.id, source_type=SourceType.WEBSITE,
                   source_url=url, title="Old", content="#[sku.price]" if index == 1 else "Old public page",
                   created_at=datetime.now(UTC) - timedelta(seconds=3 - index)))
        db.commit()
        rendered = []

        async def render(url, html):
            rendered.append(url)
            return "Current public page"

        async def crawl(self, url):
            await self._renderer(url, "<template>Recipe</template>")
            return [RawDocument(content="Current public page", source=url,
                    source_type=SourceType.WEBSITE, fetched_at=datetime.now(UTC),
                    metadata={"web_extraction_version": 2})]

        monkeypatch.setattr("app.services.knowledge_service.render_public_html", render)
        monkeypatch.setattr(SiteCrawler, "crawl", crawl)
        assert await KnowledgeService(db).refresh_web_sources(ArtifactScope(brand_id=brand.id)) == []
        assert rendered == urls[:2]
