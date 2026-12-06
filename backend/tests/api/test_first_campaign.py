"""A continuation spends no calls repeating a completed empty research pass."""

import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlmodel import Session

from app.market.demand import AudienceSegment, MapAssessment
from app.market.relevance import (
    CampaignReadiness,
    CampaignRecommendation,
    FirstEmailScope,
    RecommendationState,
)
from app.models.brand import Brand
from app.models.product_offer import ProductOffer
from app.services import first_campaign as flow
from app.services.market_service import JobStatus


@pytest.mark.asyncio
@pytest.mark.parametrize("second_ready,elapsed,expected,optional_gap,decisive_gap", [
    (True, 1, "campaign", False, False), (True, 1, "campaign", True, False),
    (False, 1, "no_campaign", False, False), (True, 901, "budget", False, False),
    (True, 1, "campaign", False, True),
    (False, 1, "supported_third", False, False),
    (True, 1, "new_buyer_first", False, False),
    (True, 1, "product_page", False, False),
    (True, 1, "supplied_page", False, False),
    (True, 1, "reused_page", False, False),
    (True, 1, "parallel", False, False),
    (True, 1, "fixed_product", False, False),
])
async def test_continue_reuses_empty_research_and_keeps_the_negative_first_audience(
    engine, monkeypatch, second_ready, elapsed, expected, optional_gap, decisive_gap,
):
    home_page = "https://example.com/"
    brand = Brand(name="Recorded brand", website_url=home_page)
    brand_id = brand.id
    with Session(engine) as db:
        db.add(brand)
        if expected == "fixed_product":
            parent = Brand(name=brand.name)
            db.add(parent)
            db.flush()
            db.add(ProductOffer(
                id=brand_id, parent_brand_id=parent.id, name="Extendable oak table",
                url="https://example.com/products/starter-kit",
            ))
        db.commit()
    candidates = [AudienceSegment(name=name, added_by="user",
                                  assessment=MapAssessment(compatibility="supported"))
                  for name in ("Needs unverified attribution", "Documented workflow")]
    if expected == "new_buyer_first":
        candidates[0].name = "An operator whose free Recorded brand account just hit its video limit"
    prioritize_supported = expected == "supported_third"
    if prioritize_supported:
        for candidate in candidates:
            candidate.assessment.compatibility = "unknown"
        candidates.append(AudienceSegment(name="Known product fit", added_by="user",
                          assessment=MapAssessment(compatibility="supported")))
    demand = SimpleNamespace(ranked=candidates,
                             admission_for=lambda *a, **kw: SimpleNamespace(researchable=True))
    created = []
    checked = []
    verification = []
    built = []
    question = "Can an agency see one client's tasks separately?"
    product_page = "https://example.com/products/starter-kit"
    campaign_id = uuid4()
    supplied_page = product_page if expected in {"supplied_page", "reused_page"} else None
    sources = ([] if expected == "fixed_product" else
               [SimpleNamespace(source_url=product_page if expected == "reused_page" else home_page)])
    imported = []
    map_ready = False
    scan_settled = asyncio.Event()

    class Artifacts:
        def __init__(self, _):
            pass

        def source_documents(self, _):
            return sources

        def load(self, _):
            return SimpleNamespace(fingerprint="same")

    class Knowledge:
        def __init__(self, _):
            pass

        async def refresh_imported_logo(self, _):
            return False

        async def ingest_source(self, url, **kwargs):
            assert kwargs["crawl"] is False
            assert kwargs["brand_id"] == brand_id
            imported.append(url)
            sources.append(SimpleNamespace(source_url=url))

    class Market:
        def __init__(self, _):
            # Empty but completed, current research is still a reusable result.
            self.store = SimpleNamespace(latest_research=lambda *a: (None, SimpleNamespace(problems=[])))

        def snapshot(self, _):
            return None if expected == "parallel" else object()

        def demand(self, _):
            return demand if expected != "parallel" or map_ready else None

        def relevance_status(self, _, name):
            checked.append(name)
            if prioritize_supported and name == candidates[2].name and not built:
                return SimpleNamespace(status="missing", dossier=None)
            ready = second_ready and name == candidates[1].name and (not decisive_gap or verification)
            ready = ready or (expected == "new_buyer_first" and name == candidates[0].name)
            ready = ready or (prioritize_supported and name == candidates[2].name and bool(built))
            question_scope = decisive_gap and name == candidates[0].name
            page_scope = expected in {"product_page", "supplied_page", "reused_page"} and name == candidates[1].name
            readiness = CampaignReadiness.GO_NARROW if ready or question_scope else CampaignReadiness.DISCOVERY_ONLY
            return SimpleNamespace(status="current", dossier=SimpleNamespace(
                product_gaps_to_verify=(lambda: ["Unverified causal attribution."])
                if second_ready and (not ready or optional_gap) else list,
                verified_product_questions=[],
                knowledge_id=brand_id,
                orientation="Source-backed workflow",
                first_email_scope=FirstEmailScope(
                    request="Write exactly one email. Introduce the verified workflow.",
                    status="addressed" if page_scope else "unknown",
                    workflow="View the verified kit" if page_scope else "",
                    evidence_ids=["E1"] if page_scope else [],
                    audience_decision_question=question if question_scope else "",
                    product_page_url=product_page if page_scope else "",
                ) if question_scope or page_scope else None,
                recommendation=CampaignRecommendation(
                    state=RecommendationState.RECOMMENDED_NARROW if ready or question_scope
                    else RecommendationState.DISCOVERY_ONLY,
                    readiness=readiness,
                    recommended_next_action="Verify missing attribution.", unresolved_objections=[], reasons=[],
                    allowed_evidence_ids=["E1"] if page_scope else [],
                ),
            ))

    class Campaigns:
        def __init__(self, *a):
            pass

        def create_campaign(self, request):
            created.append(request)
            return SimpleNamespace(id=campaign_id)

    async def no_new_research(*a, **kw):
        pytest.fail("A completed empty research pass must not be repurchased")

    async def verify_product_gap(brand, provider, engine, job, **kwargs):
        assert decisive_gap
        verification.append(kwargs["product_gaps"])
        job.state = "done"

    async def prepare_supported_audience(brand, provider, engine, job, **kwargs):
        built.append(kwargs["segment"])
        assert built == [candidates[2].name]
        job.state = "done"

    async def scan_market(brand, provider, engine, discover, job, **kwargs):
        assert status.preparation_steps["alternatives"] == "running"
        await asyncio.sleep(0)
        assert status.preparation_steps["buyers"] == "running"
        job.state = "done"
        scan_settled.set()

    async def map_buyers(brand, provider, engine, job, **kwargs):
        nonlocal map_ready
        await scan_settled.wait()
        assert status.preparation_steps["alternatives"] == "ready"
        assert status.preparation_steps["buyers"] == "running"
        map_ready = True
        job.state = "done"

    monkeypatch.setattr(flow, "ArtifactStore", Artifacts)
    monkeypatch.setattr(flow, "fingerprint_documents", lambda _: "same")
    monkeypatch.setattr(flow, "KnowledgeService", Knowledge)
    monkeypatch.setattr(flow, "MarketService", Market)
    monkeypatch.setattr(flow, "CampaignService", Campaigns)
    monkeypatch.setattr(flow, "_run_audience_research", no_new_research)
    monkeypatch.setattr(flow, "_run_scan", scan_market)
    monkeypatch.setattr(flow, "_run_audience_map", map_buyers)
    monkeypatch.setattr(flow, "_run_relevance_dossier", prepare_supported_audience if prioritize_supported
                        else verify_product_gap if decisive_gap else no_new_research)
    monkeypatch.setattr(flow, "_require_search", lambda *args: None)
    times = iter([0])
    monkeypatch.setattr(flow, "monotonic", lambda: next(times, elapsed))
    status = JobStatus(kind="first_campaign", brand_id=brand_id)
    await flow.prepare_first_campaign(
        brand_id, object(), engine, status, "Introduce the verified workflow.", supplied_page,
    )

    assert imported == ([product_page] if expected in {"supplied_page", "fixed_product"} else [])
    assert status.calls == 0
    assert status.preparation_steps["sources"] == ("ready" if imported else "reused")
    assert status.preparation_steps["product"] == "reused"
    assert verification == ([[question]] if decisive_gap else [])
    if prioritize_supported:
        assert status.state == "done" and status.campaign_id == campaign_id
        assert created[0].audience_segment == candidates[2].name
        assert built == [candidates[2].name]
    elif expected in {
        "campaign", "new_buyer_first", "product_page", "supplied_page", "reused_page", "parallel", "fixed_product",
    }:
        assert status.state == "done" and status.campaign_id == campaign_id
        market_status = "ready" if expected == "parallel" else "reused"
        assert status.preparation_steps["alternatives"] == status.preparation_steps["buyers"] == market_status
        assert status.preparation_steps["fit"] == status.preparation_steps["brief"] == "ready"
        assert status.audience_attempt == (2 if decisive_gap else 1)
        assert created[0].audience_segment == candidates[1].name
        assert created[0].policy_preset == "fast"
        assert created[0].intent.own_offer_acquisition
        assert created[0].intent.reader_relationship == "prospect"
        assert created[0].cta_url == (product_page if expected in {"product_page", "fixed_product"} or supplied_page else None)
        if expected == "fixed_product":
            assert created[0].product_url == product_page
            assert "only the selected product, Extendable oak table" in created[0].request
        if expected == "new_buyer_first":
            assert candidates[0].name not in checked
            assert any("separate upgrade opportunity" in message for message in status.log)
        else:
            assert candidates[0].name in checked
        assert status.audience == candidates[1].name
    elif expected == "no_campaign":
        assert status.state == "done" and not created and status.campaign_id is None
        assert status.preparation_steps["fit"] == "needs_input"
        assert "brief" not in status.preparation_steps
        assert status.audience_attempt == 2
        assert set(checked) == {candidates[0].name, candidates[1].name}
        assert any(f"Checking the next audience: {candidates[1].name}" in message
                   for message in status.log)
    else:
        assert status.state == "failed" and not created
        assert "time budget" in status.error


@pytest.mark.parametrize(("name", "usage", "requires_existing"), [
    ("A lead whose free Loom account just hit the video limit", "unknown", True),
    ("A lead whose free Zoom account just hit the video limit", "unknown", False),
    ("A support manager preparing their first walkthrough", "not_required", False),
    ("A support manager renewing a team plan", "required", True),
])
def test_existing_product_usage_is_scoped_to_the_offer(name, usage, requires_existing):
    assert flow._requires_existing_use(AudienceSegment(name=name, own_product_usage=usage), "Loom") is requires_existing
