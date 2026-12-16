"""A documented-use draft cannot silently qualify a broader audience or request."""

from uuid import uuid4

import pytest

from app.knowledge.artifacts import KnowledgeArtifacts
from app.knowledge.ledger import Evidence, EvidenceContext, EvidenceKind, EvidenceLedger
from app.market.capabilities import derive_capability_profile
from app.market.relevance import (
    CampaignReadiness,
    DefiningNeedFit,
    FirstEmailScope,
    FitVerdict,
    ProblemFitProposal,
    RankedRelevanceProposal,
    RelevanceAnalyst,
    RelevanceBand,
    RelevanceDossier,
    RelevanceProposal,
    normalize_dossier,
    recommendation_for_request,
)
from tests.market.test_relevance import ledger, positioning, research
from tests.marketing.conftest import RoleScriptedProvider, make_session

REQUEST = "Write exactly one email. Introduce the product with one clear next step."


@pytest.mark.asyncio
@pytest.mark.parametrize("reviewed_id", ["E2", "E3"])
async def test_automatic_scope_uses_reviewed_workflow_and_preserves_withholds(reviewed_id):
    evidence = ledger()
    profile = derive_capability_profile(evidence, knowledge_id=uuid4(), knowledge_version=1)
    proposal = RelevanceProposal(
        defining_need_fit=DefiningNeedFit(
            status="partial", evidence_ids=["E2"],
            unverified_requirements=["Migration without changing the support stack"],
            caveat="The complete proposed audience workflow remains unverified.",
        ),
        first_email_scope=FirstEmailScope(
            status="addressed", workflow="Try the API and get automatic migration",
            evidence_ids=["E2"], excluded_promises=["No guaranteed migration"],
        ),
        ranked_relevance=[
            RankedRelevanceProposal(evidence_id="E2", band=RelevanceBand.SUPPORT, why="API"),
            RankedRelevanceProposal(evidence_id="E3", band=RelevanceBand.WITHHOLD, why="Outside scope"),
        ],
        problem_fits=[ProblemFitProposal(problem_id="P1", verdict=FitVerdict.SOLVED, evidence_ids=["E1"])],
    )
    reviewed = FirstEmailScope(
        status="addressed", workflow="Use the documented shared-inbox API",
        evidence_ids=[reviewed_id], excluded_promises=["No automatic migration in this workflow"],
    )
    provider = RoleScriptedProvider()
    provider.push("relevance_dossier", proposal.model_dump_json())
    provider.push("first_email_scope_review", reviewed.model_dump_json())
    dossier = await RelevanceAnalyst(make_session(provider)).analyse(
        artifacts=KnowledgeArtifacts(evidence=evidence),
        knowledge_id=profile.knowledge_id, knowledge_version=1,
        research=research(), research_id=uuid4(), research_version=1,
        positioning=positioning(), market_scan_id=uuid4(), market_scan_version=1,
        capability_profile=profile, compact=True, draft_request=REQUEST,
    )
    assert len(provider.requests_for("relevance_analyst")) == 2
    recommendation = recommendation_for_request(dossier, REQUEST)
    if reviewed_id == "E2":
        assert recommendation.readiness is CampaignReadiness.GO_NARROW
        assert recommendation.eligible_subsegment == reviewed.workflow
        assert dossier.first_email_scope.excluded_promises == [
            "No guaranteed migration", "No automatic migration in this workflow",
        ]
    else:
        assert recommendation.readiness is CampaignReadiness.DISCOVERY_ONLY


def scoped_dossier(*, refs=None, withheld=False, unmet=False, request=REQUEST, unknown_required=False,
                  audience_question=None):
    evidence = ledger()
    profile = derive_capability_profile(evidence, knowledge_id=uuid4(), knowledge_version=1)
    audience = research()
    if unknown_required:
        audience.definition.required_product_capabilities = ["unknown_required_capability"]
    proposal = RelevanceProposal(
        defining_need_fit=DefiningNeedFit(
            status="partial", evidence_ids=["E2"],
            unverified_requirements=["Migration without changing the support stack"],
            caveat="The complete proposed audience workflow remains unverified.",
        ),
        first_email_scope=FirstEmailScope(
            request="A model cannot bind this licence to another request",
            status="addressed", workflow="Collaborate through the documented shared-inbox API",
            evidence_ids=refs if refs is not None else ["E2"],
            setup_conditions=["Connect through the documented API."],
            excluded_promises=["No disruptive migration"],
            audience_decision_question=audience_question,
            unmet_user_requirements=["The user explicitly requires no stack change."] if unmet else [],
        ),
        ranked_relevance=[RankedRelevanceProposal(
            evidence_id="E2", band=RelevanceBand.WITHHOLD if withheld else RelevanceBand.SUPPORT,
            why="Documented mechanism.",
        )],
        problem_fits=[ProblemFitProposal(problem_id="P1", verdict=FitVerdict.SOLVED, evidence_ids=["E1"])],
    )
    return normalize_dossier(
        proposal, ledger=evidence, research=audience, positioning=positioning(),
        knowledge_id=profile.knowledge_id, knowledge_version=1,
        research_id=uuid4(), research_version=1, market_scan_id=uuid4(), market_scan_version=1,
        capability_profile=profile, draft_request=request,
    )


def test_first_email_scope_does_not_upgrade_the_complete_audience_or_another_request():
    dossier = scoped_dossier()
    assert dossier.recommendation.readiness is CampaignReadiness.DISCOVERY_ONLY
    assert dossier.defining_need_fit.status == "partial"
    assert dossier.first_email_scope.request == REQUEST
    scoped = recommendation_for_request(dossier, REQUEST)
    assert scoped.readiness is CampaignReadiness.GO_NARROW
    assert scoped.allowed_evidence_ids == dossier.recommendation.allowed_evidence_ids
    assert not scoped.qualified_companies
    assert recommendation_for_request(dossier, REQUEST + " Guarantee no migration.") is dossier.recommendation
    assert recommendation_for_request(dossier, "") is dossier.recommendation
    restored = RelevanceDossier.model_validate_json(dossier.model_dump_json())
    assert recommendation_for_request(restored, REQUEST).readiness is CampaignReadiness.GO_NARROW


def test_previous_interpretation_only_refreshes_unapproved_first_email_scopes():
    approved = scoped_dossier()
    approved.interpretation_version = 32
    assert approved.uses_current_interpretation()
    blocked = scoped_dossier(unmet=True)
    blocked.interpretation_version = 32
    assert not blocked.uses_current_interpretation()
    blocked.first_email_scope = None
    assert blocked.uses_current_interpretation()


@pytest.mark.parametrize("options", [
    {"refs": ["invented"]}, {"refs": ["E2", "invented"]},
    {"refs": ["E1"]}, {"withheld": True}, {"unmet": True}, {"request": ""},
    {"unknown_required": True},
])
def test_invalid_or_unsatisfied_scope_cannot_license_a_draft(options):
    dossier = scoped_dossier(**options)
    assert recommendation_for_request(dossier, REQUEST).readiness is CampaignReadiness.DISCOVERY_ONLY


def test_explicit_missing_user_requirement_blocks_even_a_globally_positive_audience():
    from app.market.relevance import RecommendationState

    dossier = scoped_dossier(unmet=True)
    dossier.recommendation = dossier.recommendation.model_copy(update={
        "state": RecommendationState.RECOMMENDED, "readiness": CampaignReadiness.GO,
    })
    assert recommendation_for_request(dossier, REQUEST).readiness is CampaignReadiness.DISCOVERY_ONLY


def test_known_fact_selected_for_the_scoped_email_gets_ordinary_contract_checks():
    dossier = scoped_dossier(refs=["E2", "E3"])
    assert "E3" in dossier.recommendation.allowed_evidence_ids
    assert recommendation_for_request(dossier, REQUEST).readiness is CampaignReadiness.GO_NARROW
    assert any(item.evidence_id == "E3" and item.band is RelevanceBand.SUPPORT
               for item in dossier.ranked_relevance)


def test_generic_workflow_does_not_license_an_email_with_a_decisive_audience_gap():
    question = "Can an agency see one client's tasks separately?"
    dossier = scoped_dossier(audience_question=question)
    assert dossier.first_email_scope.audience_decision_question == question
    assert recommendation_for_request(dossier, REQUEST).readiness is CampaignReadiness.DISCOVERY_ONLY


@pytest.mark.asyncio
@pytest.mark.parametrize("case", [
    "publish_and_share", "pricing_feature", "unverified_pricing_feature",
    "custom_domain_required", "unverified_destination",
])
async def test_partial_registration_scope_gets_one_closed_review(case):
    pricing = "https://forms.example/pricing"
    evidence = EvidenceLedger(entries=[
        Evidence(
            id="E24", kind=EvidenceKind.FEATURE,
            claim="Generate a QR code after publishing a form.",
            verbatim="After publishing your form, click Share, then click the QR code icon.",
            source="https://forms.example/help/qr",
            context=EvidenceContext(source_kind="official_documentation", claim_scope="capability"),
        ),
        Evidence(
            id="E1", kind=EvidenceKind.PRICE, claim="Free plan with 1,000 responses per month.",
            verbatim="Free forever. 1,000 responses/month.", source=pricing,
            context=EvidenceContext(source_kind="vendor_statement", claim_scope="offer",
                                    verification="source_metadata_changed_review_required"),
            source_references=[{"source": pricing, "source_type": "website"}],
        ),
    ])
    if case in {"pricing_feature", "unverified_pricing_feature"}:
        anchor = evidence.entries[1]
        anchor.kind = EvidenceKind.FEATURE
        anchor.claim = "Publish forms on the free plan."
        anchor.verbatim = "Free plan: publish a form."
        anchor.context.claim_scope = "capability"
        if case == "unverified_pricing_feature":
            anchor.source_references = []
    profile = derive_capability_profile(evidence, knowledge_id=uuid4(), knowledge_version=1)
    request = "Write one email about publishing an event registration form and sharing its QR code."
    if case == "custom_domain_required":
        request += " The form must be on the organizer's own domain on the free plan."
    audience = research().model_copy(update={"audience_name": "Event organizers managing registrations"})
    scope = FirstEmailScope(
        status="partial", workflow="Publish a registration form and share its QR code.",
        evidence_ids=["E24", "E1"], audience_decision_question="How fast can AI build the form?",
    )
    proposal = RelevanceProposal(
        defining_need_fit=DefiningNeedFit(
            status="partial", evidence_ids=["E24"],
            caveat="The buyer also wants automatic response routing, which is not established.",
        ),
        problem_fits=[ProblemFitProposal(problem_id="P1", verdict=FitVerdict.UNSUPPORTED)],
        first_email_scope=scope,
    )
    reviewed = scope.model_copy(update={
        "status": "addressed",
        "audience_decision_question": "",
        "product_page_url": pricing if case != "unverified_destination" else "https://other.example/pricing",
        "setup_conditions": ["Publish the form before generating the QR code."],
        "excluded_promises": ["Free QR access, AI-assisted building and response routing."],
    })
    if case == "custom_domain_required":
        reviewed = reviewed.model_copy(update={
            "status": "partial", "unmet_user_requirements": ["Free custom-domain hosting."],
        })
    provider = RoleScriptedProvider()
    provider.push("relevance_dossier", proposal.model_dump_json())
    provider.push("first_email_scope_review", reviewed.model_dump_json())
    dossier = await RelevanceAnalyst(make_session(provider)).analyse(
        artifacts=KnowledgeArtifacts(evidence=evidence),
        knowledge_id=profile.knowledge_id, knowledge_version=1,
        research=audience, research_id=uuid4(), research_version=1,
        positioning=positioning(), market_scan_id=uuid4(), market_scan_version=1,
        capability_profile=profile, compact=True, draft_request=request,
    )
    assert len(provider.requests_for("relevance_analyst")) == 2
    assert dossier.defining_need_fit.status == "partial"
    assert dossier.problem_fits[0].verdict == FitVerdict.UNSUPPORTED
    assert dossier.recommendation.readiness is CampaignReadiness.DISCOVERY_ONLY
    recommendation = recommendation_for_request(dossier, request)
    if case in {"publish_and_share", "pricing_feature"}:
        assert recommendation.readiness is CampaignReadiness.GO_NARROW
        assert dossier.first_email_scope.product_page_url == pricing
        assert dossier.first_email_scope.setup_conditions == reviewed.setup_conditions
        assert recommendation_for_request(dossier, REQUEST).readiness is CampaignReadiness.DISCOVERY_ONLY
    else:
        assert recommendation.readiness is CampaignReadiness.DISCOVERY_ONLY
        assert not dossier.first_email_scope.product_page_url
        if case == "custom_domain_required":
            assert recommendation.reasons == ["Free custom-domain hosting."]


@pytest.mark.asyncio
@pytest.mark.parametrize(("destination", "case"), [
    ("https://example.com/products/starter-kit", "admitted"),
    ("https://example.com/products/different-kit", "unverified_url"),
    ("https://example.com/products/starter-kit", "withheld"),
    ("https://example.com/products/starter-kit", "stock_required"),
    ("https://example.com/products/starter-kit", "audience_gap"),
])
async def test_product_page_draft_keeps_validated_route_and_commercial_limits(destination, case):
    evidence = ledger()
    product = evidence.get("E2")
    assert product is not None
    product.source = "https://example.com/products/starter-kit"
    product.context = EvidenceContext(source_kind="official_documentation", claim_scope="capability",
                                      verification="quote_verified_in_material")
    profile = derive_capability_profile(evidence, knowledge_id=uuid4(), knowledge_version=1)
    request = REQUEST + (" Guarantee the item is in stock." if case == "stock_required" else "")
    scope = FirstEmailScope(status="addressed", workflow="Route support through one shared inbox; view the kit.",
                            evidence_ids=["E2"], product_page_url=destination)
    proposal = RelevanceProposal(
        defining_need_fit=DefiningNeedFit(status="partial", evidence_ids=["E2"],
                                         caveat="Some audiences require a different stack."),
        first_email_scope=scope,
        ranked_relevance=[RankedRelevanceProposal(evidence_id="E2", why="Product mechanism",
            band=RelevanceBand.WITHHOLD if case == "withheld" else RelevanceBand.SUPPORT)],
        problem_fits=[ProblemFitProposal(problem_id="P1", verdict=FitVerdict.SOLVED, evidence_ids=["E1"])],
    )
    reviewed = scope
    if case == "stock_required":
        reviewed = scope.model_copy(update={"status": "partial", "unmet_user_requirements": ["Verified stock"]})
    elif case == "audience_gap":
        reviewed = scope.model_copy(update={"status": "partial",
                                           "audience_decision_question": "Can teams separate each client's inbox?"})
    provider = RoleScriptedProvider()
    provider.push("relevance_dossier", proposal.model_dump_json())
    provider.push("first_email_scope_review", reviewed.model_dump_json())
    dossier = await RelevanceAnalyst(make_session(provider)).analyse(
        artifacts=KnowledgeArtifacts(evidence=evidence), knowledge_id=profile.knowledge_id, knowledge_version=1,
        research=research(), research_id=uuid4(), research_version=1,
        positioning=positioning(), market_scan_id=uuid4(), market_scan_version=1,
        capability_profile=profile, compact=True, draft_request=request,
    )
    recommendation = recommendation_for_request(dossier, request)
    if case == "admitted":
        assert recommendation.readiness is CampaignReadiness.GO_NARROW
        assert "does not quote a price" in recommendation.recommended_next_action
        assert dossier.first_email_scope.product_page_url == destination
        assert any("availability" in item for item in dossier.first_email_scope.excluded_promises)
        assert recommendation_for_request(dossier, request + " Change the offer.").readiness is CampaignReadiness.DISCOVERY_ONLY
    else:
        assert recommendation.readiness is CampaignReadiness.DISCOVERY_ONLY
        assert not dossier.first_email_scope.product_page_url


def test_scoped_constraints_and_task_reach_strategy_without_erasing_the_rejected_promise():
    from types import SimpleNamespace

    from app.market.relevance import RelevanceStatus
    from app.marketing.intelligence import (
        AudienceResearchMatch,
        AudienceResolution,
        build_campaign_intelligence,
    )

    dossier = scoped_dossier()
    match = AudienceResearchMatch(status=AudienceResolution.LOADED,
                                  row=SimpleNamespace(id=dossier.audience_research_id, version=1),
                                  research=research())
    context = build_campaign_intelligence(
        selected_audience=research().audience_name, match=match, ledger=ledger(),
        dossier_status=RelevanceStatus(audience_name=research().audience_name, status="current", dossier=dossier),
        campaign_request=REQUEST,
    )
    assert context.readiness is CampaignReadiness.GO_NARROW
    assert context.selected_need == dossier.first_email_scope.workflow
    rendered = context.render_for_strategy()
    assert "Do not promise: No disruptive migration" in rendered
    assert "Not established: Migration without changing the support stack" in rendered
    assert "Connect through the documented API." in rendered
    constraints = context.constraints_for(["E2"], ledger())
    assert "Connect through the documented API." not in constraints
    assert "Do not promise: No disruptive migration" in constraints
