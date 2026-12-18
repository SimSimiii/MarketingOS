import json
from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlmodel import Session

from app.ai.base import ProviderCallError
from app.ai.factory import get_ai_provider
from app.core.config import get_settings
from app.knowledge.artifacts import BusinessProfile, Grounding, KnowledgeArtifacts
from app.knowledge.ledger import Evidence, EvidenceContext, EvidenceKind, EvidenceLedger
from app.knowledge.store import ArtifactScope, ArtifactStore, fingerprint_documents
from app.main import app
from app.market.audience_research import (
    AudienceProblem,
    AudienceResearch,
    EvidenceReference,
    ProblemImportanceSignal,
    ReportedMethod,
    SourceReference,
)
from app.market.radar import MarketSnapshot
from app.market.relevance import (
    INTERPRETATION_VERSION,
    CampaignReadiness,
    CampaignRecommendation,
    DefiningNeedFit,
    DossierEvidence,
    FirstEmailScope,
    ProblemFit,
    RankedRelevanceItem,
    RelevanceDossier,
    ValueProposition,
)
from app.marketing.acquisition import DEFAULT_ACQUISITION_OBJECTIVE, acquisition_choices
from app.models.generated_asset import GeneratedAsset
from app.services.market_service import MarketService
from tests.api.conftest import await_terminal_status
from tests.marketing.conftest import RoleScriptedProvider, campaign_brief, email_draft


@pytest.mark.parametrize("reply", [False, True])
def test_guided_choices_show_distinct_supported_arguments_and_pass_the_selection_to_the_writer(
    client, engine, provider, monkeypatch, reply,
):
    homepage = "https://notewright.example/"
    brand = client.post("/api/brands", json={"name": "Notewright", "website_url": homepage}).json()
    brand_id = UUID(brand["id"])
    audience = "Software release managers"
    request = f"Write exactly one email. {DEFAULT_ACQUISITION_OBJECTIVE}"
    facts = [
        Evidence(id=ref, kind=EvidenceKind.FEATURE, claim=claim, verbatim=claim, source=homepage,
                 context=EvidenceContext(source_kind="official_documentation", claim_scope="capability"))
        for ref, claim in (
            ("E1", "Notewright turns GitHub pull requests into release-note drafts."),
            ("E2", "Notewright publishes a customer-facing changelog."),
            ("E3", "Notewright sends update alerts over Slack."),
            ("E7", "Notewright lets teams group changelog updates by product."),
        )
    ]
    terms = [
        Evidence(id=ref, kind=kind, claim=quote, verbatim=quote, source=homepage,
                 context=EvidenceContext(source_kind="official_documentation", claim_scope="offer",
                                         verification=verification))
        for ref, kind, quote, verification in (
            ("E4", EvidenceKind.PRICE, "A $20 setup fee is added to each order.", "quote_verified_in_material"),
            ("E5", EvidenceKind.FEATURE, "The service is available only in the United States.", "quote_verified_in_material"),
            ("E6", EvidenceKind.PRICE, "A $100 rush fee may apply.", "unknown"),
        )
    ]
    facts.extend(terms)
    stories = ["We spend hours collecting merged changes.", "We need one customer-facing page for our updates."]
    source_url = "https://forum.example/releases"
    method_quote = "We track updates in a shared spreadsheet."
    method_advantage = "Everyone on our team can edit our spreadsheet."
    research = AudienceResearch(
        audience_name=audience, candidate_kind="adjacent",
        sources=[SourceReference(id="S1", requested_url=source_url, final_url=source_url,
                                 tier=1, fetched_at=datetime.now(UTC), content_hash="test")],
        problems=[
            AudienceProblem(id=f"P{index}", statement=text, grounding=Grounding.GROUNDED,
                            evidence=[EvidenceReference(source_id="S1", quote=text)])
            for index, text in enumerate(stories, start=1)
        ],
    )
    research.problems[1].current_method = ReportedMethod(
        use=EvidenceReference(source_id="S1", quote=method_quote),
        advantage=EvidenceReference(source_id="S1", quote=method_advantage),
    )
    artifacts = KnowledgeArtifacts(
        business=BusinessProfile(company_name="Notewright", what_it_does="publishes release notes"),
        evidence=EvidenceLedger(entries=facts),
    )
    scope = ArtifactScope(brand_id=brand_id)
    with Session(engine) as db:
        store = ArtifactStore(db)
        store.save(scope, artifacts, fingerprint_documents([]))
        market = MarketService(db)
        market.store.save_research(brand_id, research, None)
        market.store.save_scan(brand_id, MarketSnapshot())
        inputs = market._relevance_inputs(brand_id, audience)
        recommendation = CampaignRecommendation(
            state="RECOMMENDED", readiness="GO", allowed_evidence_ids=[fact.id for fact in facts],
            allowed_claims=[fact.claim for fact in facts],
        )
        dossier = RelevanceDossier(
            schema_version=2, interpretation_version=INTERPRETATION_VERSION,
            audience_name=audience, audience_research_id=inputs.research_row.id,
            audience_research_version=inputs.research_row.version,
            knowledge_id=inputs.knowledge_row.id, knowledge_version=inputs.knowledge_row.version,
            market_scan_id=inputs.market_scan_row.id, market_scan_version=inputs.market_scan_row.version,
            capability_profile_id=inputs.capability_profile_row.id,
            capability_profile_version=inputs.capability_profile_row.version,
            qualification_fingerprint=inputs.qualification_fingerprint, recommendation=recommendation,
            defining_need_fit=DefiningNeedFit(
                status="addressed", evidence_ids=["E1"],
                setup_conditions=[f"{term.claim} ({term.id})" for term in terms],
            ),
            evidence=[DossierEvidence.of(fact) for fact in facts],
            ranked_relevance=[
                RankedRelevanceItem(evidence_id=ref, band="LEAD", why="Relevant", problem_ids=[problem])
                for ref, problem in (("E1", "P1"), ("E2", "P2"), ("E3", "P1"))
            ],
            problem_fits=[
                ProblemFit(problem_id="P1", verdict="ADDRESSED", evidence_ids=["E1", "E3"]),
                ProblemFit(problem_id="P2", verdict="ADDRESSED", evidence_ids=["E2", "E7"]),
            ],
        )
        row = market.store.save_dossier(brand_id, dossier)
        observation = "We had to fund a customer-facing page before our next update."
        reference = EvidenceReference(source_id="S1", quote=observation)
        researched_priority = research.model_copy(deep=True)
        urgent_problem = researched_priority.problems[1]
        urgent_problem.evidence.append(reference)
        urgent_problem.importance_signals = [
            ProblemImportanceSignal(kind="seeking_solution", observation=observation, evidence=reference),
        ]
        priority_options = acquisition_choices(
            row.id, dossier, recommendation, researched_priority, artifacts.evidence, request, set(),
        )
        assert [choice.evidence_ids for choice in priority_options] == [["E2"], ["E1"]]
        excluded_options = acquisition_choices(
            row.id, dossier, recommendation, researched_priority, artifacts.evidence, request, {"E2"},
        )
        assert [choice.evidence_ids for choice in excluded_options] == [["E1"]]
        scoped_options = acquisition_choices(
            row.id, dossier, recommendation.model_copy(update={"readiness": CampaignReadiness.GO_NARROW}),
            research, artifacts.evidence, request, set(),
        )
        assert [choice.evidence_ids for choice in scoped_options] == [["E1"]]
        caveat = "Plan availability is undocumented."
        bounded_dossier = dossier.model_copy(update={
            "defining_need_fit": dossier.defining_need_fit.model_copy(update={
                "supported_core_workflow": "Turn pull requests into release-note drafts.",
            }),
            "problem_fits": [dossier.problem_fits[0], dossier.problem_fits[1].model_copy(update={"caveat": caveat})],
        })
        bounded_options = acquisition_choices(
            row.id, bounded_dossier, recommendation.model_copy(update={"readiness": CampaignReadiness.GO_NARROW}),
            research, artifacts.evidence, request, set(),
        )
        assert [choice.evidence_ids for choice in bounded_options] == [["E1"], ["E2"]]
        assert bounded_options[1].conditions == [caveat]
        forbidden_options = acquisition_choices(
            row.id, dossier, recommendation.model_copy(update={"forbidden_evidence_ids": ["E2"]}),
            research, artifacts.evidence, request, set(),
        )
        assert [choice.evidence_ids for choice in forbidden_options] == [["E1"]]
        scoped_dossier = dossier.model_copy(update={"first_email_scope": FirstEmailScope(
            request=request, status="addressed", evidence_ids=["E1"], workflow="Draft release notes from pull requests.",
        )})
        assert [choice.evidence_ids for choice in acquisition_choices(
            row.id, scoped_dossier, recommendation, research, artifacts.evidence, request, set(),
        )] == [["E1"], ["E2"]]
        outcome = "Give customers one changelog where they can find updates by product."
        dossier.value_propositions = [ValueProposition(
            buyer_outcome=outcome, problem_id="P2", evidence_ids=["E2", "E7"],
            conditions=["The team chooses how to group updates by product."],
        )]
        assert [choice.evidence_ids for choice in acquisition_choices(
            row.id, dossier, recommendation, research, artifacts.evidence, request, {"E7"},
        )] == [["E2"], ["E1"]]
        market.store.save_dossier(brand_id, dossier)

    created = client.post("/api/campaigns", json={
        "name": "Launch", "request": request, "brand_id": str(brand_id), "audience_segment": audience,
        "product_url": homepage, "cta_url": None if reply else homepage,
        "strategy_mode": "planned", "policy_preset": "fast",
        "intent": {"objective": "acquisition", "reader_relationship": "prospect", "own_offer_acquisition": True},
    })
    assert created.status_code == 201, created.text
    endpoint = f"/api/campaigns/{created.json()['id']}"
    advice = client.get(endpoint + "/generation-advice").json()
    choices = advice["acquisition_choices"]
    assert [[proof["evidence_id"] for proof in item["proof"]] for item in choices] == [["E2", "E7"], ["E1"]]
    assert not provider.requests
    assert client.post(endpoint + "/start", json={"acquisition_argument_id": "unlicensed"}).status_code == 422
    assert not provider.requests

    plan = json.loads(campaign_brief(1))
    benefit = "Give customers a place to find updates for their product."
    situation = "A release manager wants to share updates for several products."
    objection = "Will customers be able to find only their product's updates?"
    plan["emails"][0].update(
        problem_ids=["P2"],
        evidence_ids=["E1", "E2", "E7"],
        objection=objection,
        belief_shift="Updates can live on a customer-facing page.",
        value_case={
            "reader_benefit": benefit, "buyer_situation": situation, "evidence_ids": ["E2", "E7"],
            "mechanism": "Publish a changelog and group its updates by product.",
            "essential_proofs": [
                {"evidence_ids": ["E2"], "purpose": "show where customers find the updates"},
                {"evidence_ids": ["E7"], "purpose": "show how customers can find updates by product"},
                {"evidence_ids": ["E2", "E7"], "purpose": "repeat the workflow in more detail"},
            ],
        },
    )
    if reply:
        plan["emails"][0].update(call_to_action="How do you share updates today?", destination_kind="reply")
        # A benefit that depends on a different capability cannot ride along
        # with the selected argument just because the dossier allows both.
        plan["emails"][0]["value_case"]["evidence_ids"].append("E1")
    provider.set_default("strategist", json.dumps(plan))
    provider.set_default("email_writer", email_draft(
        subject="A page for your releases", preview="Share recent updates",
        cta="How do you share updates today?" if reply else "Visit Notewright",
        body=("If you track updates in a shared spreadsheet, give customers a page where they can find them. "
              "Notewright publishes a customer-facing changelog. Your team can group updates by product."),
    ))

    class QuotaProvider(RoleScriptedProvider):
        quota = True

        async def generate(self, request):
            if request.role == "claim_reviewer" and self.quota:
                raise ProviderCallError("Subscription exhausted", retryable=False, quota_exhausted=True)
            return await super().generate(request)

    monkeypatch.setattr(get_settings(), "ai_billing", "subscription")
    recorded = QuotaProvider(provider.defaults)
    app.dependency_overrides[get_ai_provider] = lambda: recorded
    selected = choices[0]
    started = client.post(endpoint + "/start", json={"acquisition_argument_id": selected["id"]})
    assert started.status_code == 202, started.text
    first_id = started.json()["id"]
    stopped = await_terminal_status(client, first_id)
    assert stopped["quota_resume_role"] == "claim_reviewer", stopped
    plan_calls = recorded.calls_by_role["strategist"]
    assert recorded.calls_by_role["email_writer"] == 1
    assert recorded.calls_by_role["blind_reader"] == 0
    recorded.quota = False
    resumed = client.post(f"/api/executions/{first_id}/resume")
    assert resumed.status_code == 202, resumed.text
    execution_id = resumed.json()["id"]
    finished = await_terminal_status(client, execution_id)
    assert finished["status"] == "completed", finished
    assert recorded.calls_by_role["strategist"] == plan_calls
    assert recorded.calls_by_role["email_writer"] == 1
    [buyer_call] = recorded.requests_for("blind_reader")
    assert buyer_call.template == "buyer_reader"
    assert audience in buyer_call.system_prompt
    result = client.get(f"/api/executions/{execution_id}/result").json()
    assert result["recommendation_snapshot"]["acquisition_argument"] == selected
    assert result["commercial_sources"]["audience"] == {"S1": source_url}
    assert [problem["id"] for problem in result["commercial_sources"]["audience_problems"]] == ["P2"]
    assert result["commercial_sources"]["product"]["E2"]["quote"] == facts[1].verbatim
    assert result["commercial_sources"]["product"]["E7"]["source"] == homepage
    brief = result["result"]["brief"]["emails"][0]
    assert brief["single_idea"] == outcome
    assert brief["problem_ids"] == ["P2"]
    assert brief["evidence_ids"][:2] == ["E2", "E7"]
    if reply:
        assert not brief["value_case"]["reader_benefit"]
        assert not brief["objection"]
        assert not brief["value_case"]["essential_proofs"]
    else:
        assert brief["value_case"]["reader_benefit"] == benefit
        assert brief["value_case"]["buyer_situation"] == situation
        assert brief["mechanism"] == "Publish a changelog and group its updates by product."
        assert brief["objection"] == objection
        assert brief["belief_shift"] == "Updates can live on a customer-facing page."
        assert [proof["evidence_ids"] for proof in brief["value_case"]["essential_proofs"]] == [["E2"], ["E7"]]
    assert brief["purchase_condition_evidence_ids"] == ["E4", "E5"]
    assert brief["value_case"]["switch_context"]["current_method"]["use"]["quote"] == method_quote
    assert brief["value_case"]["switch_context"]["reported_friction"] == stories[1]
    assert brief["value_case"]["switch_context"]["friction_evidence"]["quote"] == stories[1]
    writer_call = recorded.requests_for("email_writer")[0]
    assert outcome in writer_call.system_prompt
    assert (benefit in writer_call.system_prompt) is not reply
    assert (objection in writer_call.system_prompt) is not reply
    assert facts[1].claim in writer_call.system_prompt and facts[3].claim in writer_call.system_prompt
    assert method_quote in writer_call.system_prompt and method_advantage in writer_call.system_prompt
    writer_terms = writer_call.system_prompt.split("VERIFIED CONDITIONS FOR THE BUYING DECISION", 1)[1]
    assert terms[0].verbatim in writer_terms and terms[1].verbatim in writer_terms
    review_prompt = recorded.requests_for("claim_reviewer")[0].system_prompt
    assert outcome in review_prompt
    assert method_quote in review_prompt and method_advantage in review_prompt
    assert [proof["evidence_id"] for proof in selected["proof"]] == ["E2", "E7"]
    assert "group updates by product" in result["assets"][0]["content"].lower()
    assert "verified buying-condition candidates: E4, E5." in review_prompt
    [asset] = client.get(f"/api/executions/{execution_id}/assets").json()
    assert asset["asset_metadata"]["selected_brief"]["acquisition_argument"] == selected
    assert facts[1].claim in asset["content"]
    assert "If you track updates in a shared spreadsheet" in asset["content"]
    if reply:
        assert brief["destination_kind"] == "reply"
        assert not asset["asset_metadata"]["acquisition_link_missing"]
        assert "How do you share updates today?\n" in asset["content"]
        assert "How do you share updates today? →" not in asset["content"]
        review_link = client.post(f"/api/executions/{execution_id}/assets/{asset['id']}/client-review")
        assert review_link.status_code == 200, review_link.text
        with Session(engine) as db:
            saved = db.get(GeneratedAsset, UUID(asset["id"]))
            saved.asset_metadata = {**saved.asset_metadata, "acquisition_link_missing": True}
            db.add(saved)
            db.commit()
        [legacy_asset] = client.get(f"/api/executions/{execution_id}/assets").json()
        assert not legacy_asset["asset_metadata"]["acquisition_link_missing"]
        assert legacy_asset["content"] == asset["content"]
    else:
        assert homepage in asset["content_html"]

    with Session(engine) as db:
        ArtifactStore(db).save(scope, artifacts, fingerprint_documents([]))
    historical = client.get(f"/api/executions/{execution_id}/result").json()
    assert historical["commercial_sources"] == result["commercial_sources"]
    assert client.get(endpoint + "/generation-advice").json()["acquisition_choices"] == []
    assert client.post(endpoint + "/start", json={"acquisition_argument_id": selected["id"]}).status_code == 422
