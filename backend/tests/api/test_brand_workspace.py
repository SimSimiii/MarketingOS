"""Brands over HTTP: one workspace per business, and never a shared one.

The market, the sources and the compiled knowledge of a brand belong to that
brand. These tests are the guarantee the UI relies on when it scopes a page to
one: two registered businesses must never see each other's competitors, proof
queue or alerts, and the list that ranks them must count each one separately.
"""

import asyncio
import json
import time
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.ingestion.documents import SourceType
from app.knowledge.artifacts import KnowledgeArtifacts
from app.knowledge.ledger import Evidence, EvidenceKind, EvidenceLedger
from app.knowledge.store import ArtifactScope, ArtifactStore, fingerprint_documents
from app.models.agent_execution import AgentExecution
from app.models.campaign_execution import CampaignExecution
from app.models.enums import AssetType, ExecutionStatus
from app.models.generated_asset import GeneratedAsset
from app.models.knowledge_document import KnowledgeDocument
from app.models.market import ProofCandidateRow, RadarEventRow
from app.orchestration import background_jobs
from app.services.knowledge_service import KnowledgeService
from tests.api.test_knowledge_base import compile_for_brand


def make_brand(client: TestClient, name: str) -> dict:
    response = client.post("/api/brands", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def test_a_brand_is_readable_on_its_own(client: TestClient):
    brand = make_brand(client, "Notewright")

    response = client.get(f"/api/brands/{brand['id']}")

    assert response.status_code == 200, response.text
    assert response.json()["name"] == "Notewright"


def test_product_offers_keep_their_sources_and_destination_under_one_brand(client, engine):
    brand = make_brand(client, "Field & Form")
    endpoint = f"/api/brands/{brand['id']}/products"
    table_page = {"name": "Extendable oak table", "url": "https://shop.example/tables/oak?variant=160"}
    digital_page = {"name": "Room planner download", "url": "https://shop.example/digital/room-planner"}
    products = []
    for page in (table_page, digital_page):
        created = client.post(endpoint, json=page)
        assert created.status_code == 201, created.text
        product = created.json()
        products.append(product)
        assert client.get(f"/api/brands/{product['id']}").json()["product_offer"] == product
        assert client.post(endpoint, json=page).json()["id"] == product["id"]
    assert client.get(endpoint).json() == products
    assert [row["id"] for row in client.get("/api/brands").json()] == [brand["id"]]
    included = client.get("/api/brands?include_products=true").json()
    assert {row["id"] for row in included} == {brand["id"], *(product["id"] for product in products)}
    assert client.get(f"/api/brands/{products[0]['id']}/products").status_code == 404

    with Session(engine) as db:
        for product, sibling in zip(products, reversed(products), strict=True):
            db.add(KnowledgeDocument(
                title=product["name"], source_type=SourceType.WEBSITE, source_url=product["url"],
                content=f"Details for {product['name']}.", brand_id=UUID(product["id"]),
            ))
            db.add(KnowledgeDocument(
                title=sibling["name"], source_type=SourceType.WEBSITE, source_url=sibling["url"],
                content=f"Other offer: {sibling['name']}.", brand_id=UUID(product["id"]),
            ))
        db.commit()
        for product in products:
            corpus = ArtifactStore(db).corpus_for(ArtifactScope(brand_id=UUID(product["id"])))
            assert corpus.product_focus == product["name"]
            assert [document.source for document in corpus.documents] == [product["url"]]
        assert ArtifactStore(db).corpus_for(ArtifactScope(brand_id=UUID(brand["id"]))).is_empty

    for product, sibling in zip(products, reversed(products), strict=True):
        payload = {
            "brand_id": product["id"], "name": product["name"],
            "request": "Write exactly one email introducing the selected product to new buyers.",
            "intent": {"objective": "acquisition", "own_offer_acquisition": True},
        }
        rejected = client.post("/api/campaigns", json={**payload, "cta_url": sibling["url"]})
        assert rejected.status_code == 422
        prepared = client.post("/api/campaigns", json=payload)
        assert prepared.status_code == 201, prepared.text
        assert prepared.json()["cta_url"] == prepared.json()["product_url"] == product["url"]
        stranger = client.post("/api/knowledge", json={"brand_id": product["id"], "url": sibling["url"]})
        assert stranger.status_code == 422


def test_product_followup_keeps_brand_defaults_and_flags_only_its_changed_sources(client, engine, monkeypatch):
    merchant = make_brand(client, "Field & Form")
    other_merchant = make_brand(client, "Another store")
    product, sibling = [
        client.post(f"/api/brands/{merchant['id']}/products", json={
            "name": name, "url": f"https://shop.example/{path}",
        }).json()
        for name, path in [("Oak table", "table"), ("Planner", "planner")]
    ]
    defaults = {"sender_name": "Avery at Field & Form", "directions": "Write for customers in Canada."}
    preference_endpoint = "/api/brands/{}/campaign-preferences"
    assert client.put(preference_endpoint.format(merchant["id"]), json=defaults).json() == defaults
    assert client.get(preference_endpoint.format(sibling["id"])).json() == defaults
    assert client.get(preference_endpoint.format(other_merchant["id"])).json() == {"sender_name": "", "directions": ""}
    payload = {
        "brand_id": product["id"], "name": product["name"],
        "intent": {"objective": "acquisition", "own_offer_acquisition": True},
    }
    initial = client.post("/api/campaigns", json={
        **payload, "request": "Write exactly one email introducing the table to new buyers.",
    })
    assert initial.status_code == 201, initial.text
    original = initial.json()
    renewed = client.post("/api/campaigns", json={
        **payload, "request": f"Write exactly one email introducing the table for small rooms. {defaults['directions']}",
        "sender_name": defaults["sender_name"],
    })
    assert renewed.status_code == 201, renewed.text
    followup = renewed.json()
    assert followup["id"] != original["id"]
    assert followup["cta_url"] == original["cta_url"] == product["url"]
    assert followup["sender_name"] == defaults["sender_name"]
    assert original["sender_name"] is None

    product_id = UUID(product["id"])
    quote = "Oak table seats six when extended."
    retained = "Crafted in oak."
    passage = "Seat six when you extend the table."
    with Session(engine) as db:
        page = KnowledgeDocument(title="Oak table", source_type=SourceType.WEBSITE,
                                 source_url=product["url"], content=f"{quote} {retained}", brand_id=product_id)
        db.add(page)
        db.flush()
        ArtifactStore(db).save(ArtifactScope(brand_id=product_id), KnowledgeArtifacts(), fingerprint_documents([page]))
        execution = CampaignExecution(campaign_id=UUID(original["id"]), status=ExecutionStatus.COMPLETED,
                                      result={"report": {"delivered": 1, "promised": 1}})
        db.add(execution)
        db.flush()
        actor = AgentExecution(campaign_execution_id=execution.id, agent_id="email_writer", agent_name="Email Writer",
                               sequence_order=1)
        db.add(actor)
        db.flush()
        db.add(GeneratedAsset(
            campaign_execution_id=execution.id, agent_execution_id=actor.id, asset_type=AssetType.EMAIL,
            title="Make room at the table", content=f"{passage} {retained}",
            asset_metadata={"semantic_review": {
                "approved": True,
                "sources": {"E1": product["url"], "E2": product["url"]},
                "decision": {"claims": [
                    {"status": "supported", "text": text, "citations": [{"source_id": key, "quote": literal}]}
                    for text, key, literal in [(passage, "E1", quote), (retained, "E2", retained)]
                ]},
            }},
        ))
        db.commit()
        execution_id = str(execution.id)

    endpoint = f"/api/brands/{product_id}/product-source-review"
    assert client.get(endpoint).json()["impacts"] == []

    async def read_updated_page(self, source, *, brand_id, crawl):
        assert (source, brand_id, crawl) == (product["url"], product_id, False)
        row = KnowledgeDocument(title="Oak table", source_type=SourceType.WEBSITE, source_url=source,
                                content=f"Oak table seats four when extended. {retained}", brand_id=brand_id)
        self._session.add(row)
        self._session.commit()
        return [row]

    monkeypatch.setattr(KnowledgeService, "ingest_source", read_updated_page)
    review = client.post(endpoint)
    assert review.status_code == 200, review.text
    assert review.json()["evidence_needs_refresh"]
    assert [impact["passages"] for impact in review.json()["impacts"]] == [[passage]]
    assert review.json()["impacts"][0]["execution_id"] == execution_id
    assert client.get(endpoint).json() == review.json()
    assert client.get(f"/api/brands/{sibling['id']}/product-source-review").json()["impacts"] == []
    campaigns = client.get(f"/api/campaigns?brand_id={product_id}").json()
    assert {row["id"]: row["last_run_delivered_emails"] for row in campaigns} == {
        original["id"]: 1, followup["id"]: 0,
    }


@pytest.mark.parametrize("distributed", [False, True])
def test_review_pasted_email_returns_anchored_findings_and_sources(client, engine, provider, monkeypatch, distributed):
    dispatched = []
    if distributed:
        monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "api")
        monkeypatch.setenv("BACKGROUND_FUNCTION_NAME", "background")
        monkeypatch.setattr(background_jobs, "lambda_client", lambda: SimpleNamespace(
            invoke=lambda **options: dispatched.append(UUID(json.loads(options["Payload"])["job_id"])),
        ))
    brand = make_brand(client, "Notewright")
    path = f"/api/brands/{brand['id']}/draft-review"
    assert client.post(path, json={"text": "We import CSV files."}).status_code == 409
    assert not provider.calls_by_role
    url = "https://notewright.example/docs"
    quote = "Notewright imports CSV files."
    with Session(engine) as session:
        ArtifactStore(session).save(
            ArtifactScope(brand_id=UUID(brand["id"])),
            KnowledgeArtifacts(evidence=EvidenceLedger(entries=[
                Evidence(id="E1", kind=EvidenceKind.FEATURE, claim=quote, verbatim=quote, source=url),
            ])),
            fingerprint_documents([]),
        )
        session.commit()
    unsupported = "All imports are free."
    decision = {
        "verdict": "revise", "summary": "Clarify the import pricing.", "findings": [],
        "claims": [
            {"text": quote, "status": "supported", "explanation": "The guide confirms the import.",
             "citations": [{"source_id": "E1", "quote": quote}]},
            {"text": unsupported, "status": "uncertain", "explanation": "No pricing is documented.",
             "citations": [{"source_id": "E1", "quote": "Pricing starts at $0."}]},
        ],
    }
    provider.push("claim_reviewer", json.dumps(decision))
    decision["claims"][1]["citations"] = []
    provider.push("claim_reviewer", json.dumps(decision))
    response = client.post(path, json={"text": f"Subject: CSV import\n\n{quote} {unsupported}"})
    assert response.status_code == 202, response.text
    job_id = response.json()["id"]
    if distributed:
        assert dispatched == [UUID(job_id)]
        assert not provider.calls_by_role
        asyncio.run(background_jobs.execute(engine, dispatched[0], provider, context=None))
        asyncio.run(background_jobs.execute(engine, dispatched[0], provider, context=None))
    for _ in range(100):
        job = client.get(f"{path}/{job_id}").json()
        if job["state"] != "running":
            break
        time.sleep(0.02)
    assert job["state"] == "completed", job
    assert client.get(path).json() == job
    body = job["result"]
    assert not body["approved"]
    assert body["decision"]["claims"][1]["text"] == unsupported
    assert body["decision"]["claims"][1]["citations"] == []
    assert any(issue["gate"] == "claim-review" for issue in body["issues"])
    assert body["sources"] == {"E1": url}
    assert dict(provider.calls_by_role) == {"claim_reviewer": 2}


def test_blank_workspace_and_campaign_names_are_rejected(client: TestClient):
    assert client.post("/api/brands", json={"name": "   "}).status_code == 422
    assert client.post("/api/campaigns", json={
        "name": " \n ", "request": "Write exactly 1 email.",
    }).status_code == 422
    assert client.post("/api/campaigns", json={
        "name": "Valid", "request": " " * 20,
    }).status_code == 422


def test_new_names_are_trimmed_at_the_api_boundary(client: TestClient):
    brand = make_brand(client, "  Notewright  ")
    assert brand["name"] == "Notewright"
    response = client.post("/api/campaigns", json={
        "name": "  Welcome  ", "request": "  Write exactly 1 email.  ",
        "brand_id": brand["id"],
    })
    assert response.status_code == 201, response.text
    assert response.json()["name"] == "Welcome"
    assert response.json()["request"] == "Write exactly 1 email."


def test_an_unknown_brand_is_a_404_rather_than_the_first_one(client: TestClient):
    make_brand(client, "Notewright")

    response = client.get("/api/brands/8e0e2d1a-0000-4000-8000-000000000000")

    assert response.status_code == 404


def test_the_overview_counts_each_brand_separately(client: TestClient, engine):
    first = make_brand(client, "Notewright")
    second = make_brand(client, "Foldwork")
    compile_for_brand(engine, first["id"])

    client.post(f"/api/market/{first['id']}/rivals", json={"name": "Releasely"})
    client.post(f"/api/market/{second['id']}/rivals", json={"name": "Shipnotes"})
    client.post(f"/api/market/{second['id']}/rivals", json={"name": "Changelogger"})

    with Session(engine) as session:
        session.add(
            ProofCandidateRow(brand_id=UUID(first["id"]), claim="Dana Ellis vouched for us")
        )
        session.add(
            RadarEventRow(
                brand_id=UUID(second["id"]),
                headline="Shipnotes now names a customer",
                severity="acts_on_copy",
            )
        )
        session.commit()

    overview = client.get("/api/brands/overview")
    assert overview.status_code == 200, overview.text
    by_name = {row["name"]: row for row in overview.json()}

    assert by_name["Notewright"]["rivals"] == 1
    assert by_name["Foldwork"]["rivals"] == 2
    assert by_name["Notewright"]["pending_proof"] == 1
    assert by_name["Foldwork"]["pending_proof"] == 0
    assert by_name["Foldwork"]["unseen_alerts"] == 1
    assert by_name["Notewright"]["unseen_alerts"] == 0
    # Only the compiled one reports a version; registering a brand compiles
    # nothing, which is what the empty state on its workspace says.
    assert by_name["Notewright"]["knowledge_version"] == 1
    assert by_name["Notewright"]["compiled_at"] is not None
    assert by_name["Foldwork"]["knowledge_version"] is None


def test_a_muted_competitor_is_not_counted_against_the_brand(client: TestClient):
    brand = make_brand(client, "Notewright")
    rival = client.post(f"/api/market/{brand['id']}/rivals", json={"name": "Releasely"}).json()

    client.patch(f"/api/market/{brand['id']}/rivals/{rival['id']}", json={"muted": True})

    overview = client.get("/api/brands/overview").json()
    assert overview[0]["rivals"] == 0


def test_sources_are_counted_per_brand_and_a_one_off_belongs_to_nobody(client: TestClient):
    brand = make_brand(client, "Notewright")
    campaign = client.post(
        "/api/campaigns",
        json={
            "name": "Launch",
            "request": "Write me 3 emails",
            "product_description": "A note-taking app",
        },
    ).json()

    client.post(
        "/api/knowledge",
        json={"brand_id": brand["id"], "content": "Notewright drafts release notes.", "title": "About"},
    )
    client.post(
        "/api/knowledge",
        json={
            "campaign_id": campaign["id"],
            "content": "One-off copy notes for this run only.",
            "title": "Brief",
        },
    )

    overview = client.get("/api/brands/overview").json()
    assert overview[0]["sources"] == 1


def test_reading_the_site_suggests_its_look_and_saves_nothing(client: TestClient, monkeypatch):
    """The appearance form fills itself from this; the owner decides."""
    from app.api.routes import brands

    home = (
        '<html><head><meta name="theme-color" content="rgb(250, 247, 240)">'
        '<script type="application/ld+json">'
        '{"@type": "Organization", "logo": "/images/logo.png"}</script></head><body></body></html>'
    )

    async def read_home_page(url: str) -> tuple[str, str]:
        return home, "https://www.papier.example/"

    monkeypatch.setattr(brands, "read_home_page", read_home_page)
    brand = client.post(
        "/api/brands", json={"name": "Papier", "website_url": "https://papier.example"}
    ).json()

    response = client.post(f"/api/brands/{brand['id']}/style/detect")

    assert response.status_code == 200, response.text
    found = response.json()
    assert found["logo_url"] == "https://www.papier.example/images/logo.png"
    assert found["primary_color"] is None
    assert any("too pale" in note for note in found["notes"])
    assert client.get(f"/api/brands/{brand['id']}").json()["logo_url"] is None


def test_a_brand_without_a_website_has_nothing_to_read(client: TestClient):
    brand = make_brand(client, "Offline Co")

    response = client.post(f"/api/brands/{brand['id']}/style/detect")

    assert response.status_code == 400
