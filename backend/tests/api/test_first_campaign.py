"""A continuation spends no calls repeating a completed empty research pass."""

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlmodel import Session

from app.knowledge.artifacts import Grounding
from app.market.audience_research import AudienceProblem, EvidenceReference, SourceReference
from app.market.demand import AudienceSegment, MapAssessment
from app.market.relevance import (
    CampaignReadiness,
    CampaignRecommendation,
    FirstEmailScope,
    ProblemFit,
    RecommendationState,
)
from app.models.brand import Brand
from app.models.campaign import Campaign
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
    (True, 1, "event_organizer", False, False),
    (True, 1, "saved_audience", False, False),
    (True, 1, "compare_upgrade", False, False),
    (True, 1, "compare_equal", False, False),
    (True, 1, "compare_fail", False, False),
    (True, 1, "compare_budget", False, False),
    (True, 1, "compare_reuse", False, False),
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
    compare = expected.startswith("compare_")
    if compare:
        candidates.append(AudienceSegment(name="Third audience", added_by="user",
                          assessment=MapAssessment(compatibility="supported")))
    objective = "Introduce the verified workflow."
    if expected == "event_organizer":
        candidates[0].name = "Ops builders connecting forms to a CRM"
        candidates[1].name = "Event organizers managing registrations"
        objective = "Introduce the product to event organizers sharing a registration form."
    if expected == "new_buyer_first":
        candidates[0].name = "An operator whose free Recorded brand account just hit its video limit"
    prioritize_supported = expected == "supported_third"
    if prioritize_supported:
        for candidate in candidates:
            candidate.assessment.compatibility = "unknown"
        candidates.append(AudienceSegment(name="Known product fit", added_by="user",
                          assessment=MapAssessment(compatibility="supported")))
    if expected == "saved_audience":
        with Session(engine) as db:
            db.add(Campaign(brand_id=brand_id, name="Previous guided campaign",
                            audience_segment=candidates[1].name, request=f"Write exactly one email. {objective}"))
            db.commit()
    demand = SimpleNamespace(ranked=candidates,
                             named=lambda name: next(item for item in candidates if item.name == name),
                             admission_for=lambda *a, **kw: SimpleNamespace(researchable=True))
    created = []
    checked = []
    verification = []
    built = []
    researched = []
    question = "Can an agency see one client's tasks separately?"
    product_page = "https://example.com/products/starter-kit"
    campaign_id = uuid4()
    supplied_page = product_page if expected in {"supplied_page", "reused_page"} else None
    sources = ([] if expected == "fixed_product" else
               [SimpleNamespace(source_url=product_page if expected == "reused_page" else home_page)])
    imported = []
    map_ready = False
    scan_settled = asyncio.Event()
    models = {
        "rival_scout": "sonnet",
        "rival_profiler": "gpt-6.1-terra",
        "audience_cartographer": "gpt-6.2-sol",
        "relevance_analyst": "gpt-6.2-sol",
        "material_researcher": "sonnet",
    }
    checked_search = []
    monkeypatch.setattr(flow.get_settings(), "first_campaign_model_overrides", models)

    class Artifacts:
        def __init__(self, _):
            pass

        def source_documents(self, _):
            return sources

        def load(self, _):
            return SimpleNamespace(fingerprint="old" if expected == "saved_audience" else "same")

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
            self.store = SimpleNamespace(latest_research=self.latest_research)

        def latest_research(self, _, name):
            challenger = name == candidates[1].name
            if expected in {"compare_upgrade", "compare_fail"} and challenger and not researched:
                return None
            if expected in {"compare_upgrade", "compare_reuse"} and challenger:
                quote = "We spend hours reconciling changes across accounts."
                return None, SimpleNamespace(
                    sources=[SourceReference(
                        id="S1", requested_url=home_page, final_url=home_page,
                        tier=1, fetched_at=datetime.now(UTC), content_hash="test",
                    )],
                    problems=[AudienceProblem(
                        id="P1", statement=quote, grounding=Grounding.GROUNDED,
                        evidence=[EvidenceReference(source_id="S1", quote=quote)],
                    )],
                )
            return None, SimpleNamespace(problems=[])

        def snapshot(self, _):
            return None if expected == "parallel" else object()

        def demand(self, _):
            return demand if expected != "parallel" or map_ready else None

        def relevance_status(self, _, name):
            checked.append(name)
            if name == "Third audience":
                return SimpleNamespace(status="missing", dossier=None)
            if compare and name == candidates[1].name and expected != "compare_reuse" and not built:
                return SimpleNamespace(status="missing", dossier=None)
            if expected == "saved_audience" and name == candidates[1].name and not built:
                return SimpleNamespace(status="stale", stale_reasons=["knowledge_changed"], dossier=None)
            if prioritize_supported and name == candidates[2].name and not built:
                return SimpleNamespace(status="missing", dossier=None)
            ready = second_ready and (name == candidates[1].name or expected == "event_organizer") and (
                not decisive_gap or verification
            )
            ready = ready or (expected in {"new_buyer_first", "saved_audience"} and name == candidates[0].name)
            ready = ready or (prioritize_supported and name == candidates[2].name and bool(built))
            ready = ready or compare
            buyer_fit = expected in {"compare_upgrade", "compare_reuse"} and name == candidates[1].name
            question_scope = decisive_gap and name == candidates[0].name
            page_scope = expected in {"product_page", "supplied_page", "reused_page"} and name == candidates[1].name
            readiness = CampaignReadiness.GO_NARROW if ready or question_scope else CampaignReadiness.DISCOVERY_ONLY
            return SimpleNamespace(status="current", dossier=SimpleNamespace(
                product_gaps_to_verify=(lambda: ["Unverified causal attribution."])
                if second_ready and (not ready or optional_gap) else list,
                verified_product_questions=[],
                problem_fits=[ProblemFit(problem_id="P1", verdict="ADDRESSED", evidence_ids=["E1"])] if buyer_fit else [],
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
                    allowed_evidence_ids=["E1"] if page_scope or buyer_fit else [],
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

    async def research_challenger(brand, provider, engine, job, *, segment, **kwargs):
        assert expected in {"compare_upgrade", "compare_fail"}
        researched.append(segment)
        if expected == "compare_fail":
            job.state = "failed"
            job.error = "Subscription quota reached during research."
        else:
            job.state = "done"

    async def verify_product_gap(brand, provider, engine, job, **kwargs):
        assert decisive_gap
        assert kwargs["model_overrides"] == models
        verification.append(kwargs["product_gaps"])
        job.state = "done"

    async def prepare_supported_audience(brand, provider, engine, job, **kwargs):
        built.append(kwargs["segment"])
        assert built == [candidates[2 if prioritize_supported else 1].name]
        job.state = "done"

    async def recompile(brand, engine, provider, job, **kwargs):
        assert expected == "saved_audience"
        job.state = "completed"

    async def scan_market(brand, provider, engine, discover, job, **kwargs):
        assert kwargs["overrides"] == models
        assert status.preparation_steps["alternatives"] == "running"
        await asyncio.sleep(0)
        assert status.preparation_steps["buyers"] == "running"
        job.state = "done"
        scan_settled.set()

    async def map_buyers(brand, provider, engine, job, **kwargs):
        nonlocal map_ready
        assert expected == "parallel"
        assert kwargs["overrides"] == models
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
    monkeypatch.setattr(flow, "_compile", recompile)
    monkeypatch.setattr(flow, "_run_audience_research", research_challenger if compare else no_new_research)
    monkeypatch.setattr(flow, "_run_scan", scan_market)
    monkeypatch.setattr(flow, "_run_audience_map", map_buyers)
    monkeypatch.setattr(flow, "_run_relevance_dossier", prepare_supported_audience
                        if prioritize_supported or expected == "saved_audience" or compare
                        else verify_product_gap if decisive_gap else no_new_research)
    def require_search(provider, role, *, overrides):
        assert overrides == models
        checked_search.append(role)

    monkeypatch.setattr(flow, "_require_search", require_search)
    times = iter([0])
    monkeypatch.setattr(flow, "monotonic", lambda: next(
        times, 901 if expected == "compare_budget" and status.audience_attempt > 1 else elapsed,
    ))
    status = JobStatus(kind="first_campaign", brand_id=brand_id)
    await flow.prepare_first_campaign(
        brand_id, object(), engine, status, objective, supplied_page,
        sender_name="Avery at Field & Form" if expected == "fixed_product" else "",
    )

    assert imported == ([product_page] if expected in {"supplied_page", "fixed_product"} else [])
    assert status.calls == 0
    assert status.preparation_steps["sources"] == ("ready" if imported else "reused")
    assert status.preparation_steps["product"] == ("ready" if expected == "saved_audience" else "reused")
    assert checked_search == {
        "parallel": ["rival_scout", "audience_cartographer"],
    }.get(expected, ["audience_researcher"] if expected in {"compare_upgrade", "compare_fail"}
          else ["material_researcher"] if decisive_gap else [])
    assert verification == ([[question]] if decisive_gap else [])
    if compare:
        winner = candidates[1 if expected in {"compare_upgrade", "compare_reuse"} else 0].name
        assert status.state == "done" and status.campaign_id == campaign_id
        assert status.audience == winner
        assert [item.audience_segment for item in created] == [winner]
        assert status.audience_attempt == (1 if expected == "compare_reuse" else 2)
        assert built == ([candidates[1].name] if expected in {"compare_upgrade", "compare_equal"} else [])
        assert researched == ([candidates[1].name] if expected in {"compare_upgrade", "compare_fail"} else [])
        if expected == "compare_upgrade":
            assert "verified buyer problem" in status.summary
        if expected in {"compare_budget", "compare_fail"}:
            assert "comparison could not finish" in status.summary
    elif prioritize_supported:
        assert status.state == "done" and status.campaign_id == campaign_id
        assert created[0].audience_segment == candidates[2].name
        assert built == [candidates[2].name]
    elif expected in {
        "campaign", "new_buyer_first", "product_page", "supplied_page", "reused_page", "parallel", "fixed_product",
        "event_organizer", "saved_audience",
    }:
        assert status.state == "done" and status.campaign_id == campaign_id
        market_status = "ready" if expected == "parallel" else "reused"
        assert status.preparation_steps["alternatives"] == status.preparation_steps["buyers"] == market_status
        assert status.preparation_steps["fit"] == status.preparation_steps["brief"] == "ready"
        assert status.audience_attempt == (1 if expected in {"new_buyer_first", "saved_audience"} else 2)
        assert created[0].audience_segment == candidates[1].name
        assert created[0].policy_preset == "fast"
        assert created[0].intent.own_offer_acquisition
        assert created[0].intent.reader_relationship == "prospect"
        assert created[0].cta_url == (product_page if expected in {"product_page", "fixed_product"} or supplied_page else None)
        if expected == "fixed_product":
            assert created[0].product_url == product_page
            assert created[0].sender_name == "Avery at Field & Form"
            assert "only the selected product, Extendable oak table" in created[0].request
        if expected == "new_buyer_first":
            assert candidates[0].name not in checked
            assert any("separate upgrade opportunity" in message for message in status.log)
        elif expected == "saved_audience":
            assert candidates[0].name not in checked
            assert built == [candidates[1].name]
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


def test_comparison_requires_product_proof_within_the_requested_email_scope():
    url = "https://example.com/buyer-account"
    quote = "We spend hours reconciling changes across accounts."
    research = SimpleNamespace(
        sources=[SourceReference(
            id="S1", requested_url=url, final_url=url, tier=1, fetched_at=datetime.now(UTC), content_hash="test",
        )],
        problems=[AudienceProblem(
            id="P1", statement=quote, grounding=Grounding.GROUNDED,
            evidence=[EvidenceReference(source_id="S1", quote=quote)],
        )],
    )
    request = "Write exactly one email about the documented workflow."
    scope = FirstEmailScope(status="addressed", request=request, evidence_ids=["E2"])
    dossier = SimpleNamespace(
        first_email_scope=scope, problem_fits=[ProblemFit(problem_id="P1", verdict="ADDRESSED", evidence_ids=["E1"])],
    )
    recommendation = CampaignRecommendation(
        state=RecommendationState.RECOMMENDED_NARROW, readiness=CampaignReadiness.GO_NARROW,
        allowed_evidence_ids=["E1", "E2"],
    )
    assert not flow._has_addressed_buyer_problem(research, dossier, recommendation, request)
    scope.evidence_ids.append("E1")
    assert flow._has_addressed_buyer_problem(research, dossier, recommendation, request)
    dossier.problem_fits[0].evidence_ids.append("E3")
    assert not flow._has_addressed_buyer_problem(research, dossier, recommendation, request)
    dossier.problem_fits[0].evidence_ids.remove("E3")
    recommendation.forbidden_evidence_ids.append("E1")
    assert not flow._has_addressed_buyer_problem(research, dossier, recommendation, request)
