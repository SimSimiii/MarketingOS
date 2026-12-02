"""A continuation spends no calls repeating a completed empty research pass."""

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
from app.services import first_campaign as flow
from app.services.market_service import JobStatus


@pytest.mark.asyncio
@pytest.mark.parametrize("second_ready,elapsed,expected,optional_gap,decisive_gap", [
    (True, 1, "campaign", False, False), (True, 1, "campaign", True, False),
    (False, 1, "no_campaign", False, False), (True, 901, "budget", False, False),
    (True, 1, "campaign", False, True),
    (False, 1, "supported_third", False, False),
    (True, 1, "new_buyer_first", False, False),
])
async def test_continue_reuses_empty_research_and_keeps_the_negative_first_audience(
    engine, monkeypatch, second_ready, elapsed, expected, optional_gap, decisive_gap,
):
    brand = Brand(name="Recorded brand", website_url="https://example.com/")
    brand_id = brand.id
    with Session(engine) as db:
        db.add(brand)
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
    campaign_id = uuid4()

    class Artifacts:
        def __init__(self, _):
            pass

        def source_documents(self, _):
            return ["already read"]

        def load(self, _):
            return SimpleNamespace(fingerprint="same")

    class Knowledge:
        def __init__(self, _):
            pass

        async def refresh_imported_logo(self, _):
            return False

    class Market:
        def __init__(self, _):
            # Empty but completed, current research is still a reusable result.
            self.store = SimpleNamespace(latest_research=lambda *a: (None, SimpleNamespace(problems=[])))

        def snapshot(self, _):
            return object()

        def demand(self, _):
            return demand

        def relevance_status(self, _, name):
            checked.append(name)
            if prioritize_supported and name == candidates[2].name and not built:
                return SimpleNamespace(status="missing", dossier=None)
            ready = second_ready and name == candidates[1].name and (not decisive_gap or verification)
            ready = ready or (expected == "new_buyer_first" and name == candidates[0].name)
            ready = ready or (prioritize_supported and name == candidates[2].name and bool(built))
            question_scope = decisive_gap and name == candidates[0].name
            readiness = CampaignReadiness.GO_NARROW if ready or question_scope else CampaignReadiness.DISCOVERY_ONLY
            return SimpleNamespace(status="current", dossier=SimpleNamespace(
                product_gaps_to_verify=(lambda: ["Unverified causal attribution."])
                if second_ready and (not ready or optional_gap) else list,
                verified_product_questions=[],
                knowledge_id=brand_id,
                orientation="Source-backed workflow",
                first_email_scope=FirstEmailScope(
                    request="Write exactly one email. Introduce the verified workflow.",
                    audience_decision_question=question,
                ) if question_scope else None,
                recommendation=CampaignRecommendation(
                    state=RecommendationState.RECOMMENDED_NARROW if ready or question_scope
                    else RecommendationState.DISCOVERY_ONLY,
                    readiness=readiness,
                    recommended_next_action="Verify missing attribution.", unresolved_objections=[], reasons=[],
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

    monkeypatch.setattr(flow, "ArtifactStore", Artifacts)
    monkeypatch.setattr(flow, "fingerprint_documents", lambda _: "same")
    monkeypatch.setattr(flow, "KnowledgeService", Knowledge)
    monkeypatch.setattr(flow, "MarketService", Market)
    monkeypatch.setattr(flow, "CampaignService", Campaigns)
    monkeypatch.setattr(flow, "_run_audience_research", no_new_research)
    monkeypatch.setattr(flow, "_run_relevance_dossier", prepare_supported_audience if prioritize_supported
                        else verify_product_gap if decisive_gap else no_new_research)
    monkeypatch.setattr(flow, "_require_search", lambda *args: None)
    times = iter([0, elapsed, elapsed, elapsed])
    monkeypatch.setattr(flow, "monotonic", lambda: next(times))
    status = JobStatus(kind="first_campaign", brand_id=brand_id)
    await flow.prepare_first_campaign(brand_id, object(), engine, status, "Introduce the verified workflow.")

    assert status.calls == 0
    assert verification == ([[question]] if decisive_gap else [])
    if prioritize_supported:
        assert status.state == "done" and status.campaign_id == campaign_id
        assert created[0].audience_segment == candidates[2].name
        assert built == [candidates[2].name]
    elif expected in {"campaign", "new_buyer_first"}:
        assert status.state == "done" and status.campaign_id == campaign_id
        assert created[0].audience_segment == candidates[1].name
        assert created[0].policy_preset == "fast"
        assert created[0].intent.own_offer_acquisition
        assert created[0].intent.reader_relationship == "prospect"
        if expected == "new_buyer_first":
            assert candidates[0].name not in checked
            assert any("separate upgrade opportunity" in message for message in status.log)
        else:
            assert candidates[0].name in checked
        assert status.audience == candidates[1].name
    elif expected == "no_campaign":
        assert status.state == "done" and not created and status.campaign_id is None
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
