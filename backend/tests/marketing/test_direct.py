import json
from dataclasses import replace

import pytest

from app.knowledge.artifacts import CallToAction, Fact
from app.knowledge.corpus import Document
from app.knowledge.ledger import Evidence, EvidenceKind
from app.marketing.contract import parse_contract
from app.marketing.direct import direct_brief
from app.marketing.email_copy import render_email
from app.marketing.forecast import forecast
from app.marketing.intent import CampaignIntent
from app.marketing.pipeline import EmailCampaignPipeline
from app.marketing.policy import PRESETS
from app.marketing.request import CampaignRequest
from tests.marketing.conftest import (
    READ_FAIL,
    READ_PASS,
    FakeKnowledgeGateway,
    RoleScriptedProvider,
    artifacts_fixture,
    campaign_brief,
    email_draft,
    make_session,
)


def inputs():
    request = CampaignRequest(name="Activate", request="Write exactly one activation email",
                              intent=CampaignIntent(objective="activation", reader_relationship="customer"))
    artifacts = artifacts_fixture()
    artifacts.offer.calls_to_action = [CallToAction(label="Start the trial", url="https://example.com/start")]
    policy = PRESETS["balanced"].model_copy(update={"strategy_mode": "auto"})
    return request, artifacts, policy


@pytest.mark.parametrize(("link", "sender_name"), [
    (None, ""), ("https://tracking.example/offer?ref=alice%2Bpromo&sub=1", "Alice"),
])
@pytest.mark.asyncio
async def test_affiliate_acquisition_reaches_every_model_and_keeps_the_supplied_link(link, sender_name):
    _, artifacts, policy = inputs()
    request = CampaignRequest(
        name="Affiliate acquisition", request="Write exactly 1 email convincing prospective buyers to purchase.",
        intent=CampaignIntent(objective="acquisition", affiliate_purchase=True, reader_relationship="prospect"),
        product_url="https://example.com/merchant", cta_url=link, sender_name=sender_name,
        sender_role="Independent affiliate",
    )
    response = email_draft(cta="See the offer").replace("SIGNOFF: - The team", "SIGNOFF:")
    provider = RoleScriptedProvider({"strategist": campaign_brief(1), "email_writer": response})
    result = await EmailCampaignPipeline(session=make_session(provider),
        knowledge=FakeKnowledgeGateway(compiled=artifacts), policy=policy).run(request)
    assert len(result.emails) == 1, result.abort_reason
    assert result.brief.emails[0].next_step_url == (link or "")
    assert result.brief.emails[0].merchant_offer_url == request.product_url
    assert result.emails[0].sign_off == ("- Alice" if sender_name else "")
    assert not result.report.reads_expected
    assert provider.calls_by_role["blind_reader"] == 1
    assert "Affiliate acquisition" in provider.requests_for("strategist")[0].system_prompt
    assert "Write for the buying decision" in provider.requests_for("email_writer")[0].system_prompt
    assert "Affiliate acquisition review" in provider.requests_for("claim_reviewer")[0].system_prompt


@pytest.mark.parametrize("link", [None, "https://example.com/demo?source=campaign"])
@pytest.mark.asyncio
async def test_own_offer_uses_the_guided_acquisition_roles_and_a_commercial_destination(link):
    _, artifacts, policy = inputs()
    profile_only = "Profile-only claim: a customer doubled revenue using this feature."
    profile_mechanism = "Profile-only mechanism: every note ships without a review."
    artifacts.business.facts = [Fact(statement=profile_only)]
    artifacts.business.what_it_does = profile_mechanism
    request = CampaignRequest(
        name="Notewright acquisition", request="Write one email to win new customers.",
        intent=CampaignIntent(objective="acquisition", own_offer_acquisition=True, reader_relationship="prospect"),
        product_url="https://example.com", cta_url=link,
    )
    action = "Book a demo" if link else "Start the trial"
    plan = campaign_brief(1).replace("Start the trial", action)
    provider = RoleScriptedProvider({"strategist": plan, "email_writer": email_draft(cta=action)})
    result = await EmailCampaignPipeline(session=make_session(provider),
        knowledge=FakeKnowledgeGateway(compiled=artifacts), policy=policy).run(request)
    assert len(result.emails) == 1, result.abort_reason
    brief = result.brief.emails[0]
    assert brief.own_offer_acquisition and not brief.affiliate_purchase
    assert brief.next_step_url == (link or "https://example.com/start")
    assert result.emails[0].sign_off == "- Notewright"
    assert dict(provider.calls_by_role) == {"strategist": 1, "email_writer": 1, "claim_reviewer": 1, "blind_reader": 1}
    strategy = provider.requests_for("strategist")[0].system_prompt
    writer = provider.requests_for("email_writer")[0].system_prompt
    assert profile_only not in strategy and profile_only not in writer
    assert profile_mechanism not in strategy and profile_mechanism not in writer
    assert artifacts.evidence.entries[0].verbatim in writer
    assert "voice of the business selling the offer" in writer
    assert "Lien affilié" not in writer
    assert "Own-offer acquisition review" in provider.requests_for("claim_reviewer")[0].system_prompt


@pytest.mark.asyncio
@pytest.mark.parametrize(("evidence_id", "label", "payoff"), [
    ("E3", "See how release notes work", "See how merged commits become release notes"),
    ("E2", "Explore Notewright plans", "See available plans"),
])
async def test_guided_introduction_can_export_a_discovery_cta_without_plan_copy(evidence_id, label, payoff):
    _, artifacts, policy = inputs()
    excerpt = "Notewright uses your merged commits to draft release notes."
    artifacts.evidence.entries.append(Evidence(
        id="E3", kind=EvidenceKind.FEATURE, claim=excerpt, verbatim=excerpt,
        source="https://example.com/features/release-notes",
    ))
    destination = artifacts.evidence.get(evidence_id).source
    request = CampaignRequest(
        name="Introduction", request="Introduce Notewright to new customers through its release-note workflow.",
        intent=CampaignIntent(objective="acquisition", own_offer_acquisition=True),
        product_url="https://example.com",
    )
    plan = json.loads(campaign_brief(1))
    plan["emails"][0].update(
        next_step_url=destination, call_to_action=label, next_step_value=payoff,
        next_step_evidence_ids=[evidence_id],
    )
    draft = email_draft(
        subject="From merged commits to release notes", preview="Give your next release note a head start",
        body="Notewright drafts a release note in about nine seconds.", cta=label,
    ).replace("PS: The free tier stays free after the trial ends.\n", "")
    provider = RoleScriptedProvider({"strategist": json.dumps(plan), "email_writer": draft})
    result = await EmailCampaignPipeline(
        session=make_session(provider), knowledge=FakeKnowledgeGateway(compiled=artifacts), policy=policy,
    ).run(request)
    assert len(result.emails) == 1, result.abort_reason
    assert result.brief.emails[0].next_step_url == destination
    exported = render_email(result.emails[0], cta_url=destination)
    assert f"{label} → {destination}" in exported
    assert "$29" not in exported
    assert f"{label} → {destination}" in provider.requests_for("claim_reviewer")[0].system_prompt
    assert dict(provider.calls_by_role) == {"strategist": 1, "email_writer": 1, "claim_reviewer": 1, "blind_reader": 1}


@pytest.mark.asyncio
@pytest.mark.parametrize("repair_first", [False, True])
@pytest.mark.parametrize("catalogued", [False, True])
async def test_captured_commercial_link_supports_the_action_before_and_after_plan_repair(repair_first, catalogued):
    _, artifacts, policy = inputs()
    homepage = "https://example.com/"
    signup = ("https://accounts.example.net/signup?source=email" if catalogued
              else "https://example.com/signup?source=email")
    artifacts.offer.calls_to_action = [CallToAction(id="signup", label="Create an account", url=signup)] if catalogued else []
    documents = [Document(id="home", title="Notewright", source=homepage,
                          content=f"[Create an account]({signup})")]
    request = CampaignRequest(name="Acquisition", request="Write one email to win new customers.",
        intent=CampaignIntent(objective="acquisition", own_offer_acquisition=True), product_url=homepage)
    plan = json.loads(campaign_brief(1))
    plan["emails"][0].update(action_id="signup" if catalogued else "", next_step_url=signup,
                             next_step_value="Create a Notewright account",
                             call_to_action="Create an account")
    provider = RoleScriptedProvider({"strategist": json.dumps(plan),
                                     "email_writer": email_draft(cta=f"Create an account — {signup}")})
    if repair_first:
        provider.push("strategist", campaign_brief(2))
    result = await EmailCampaignPipeline(session=make_session(provider),
        knowledge=FakeKnowledgeGateway(documents=documents, compiled=artifacts), policy=policy).run(request)
    assert len(result.emails) == 1, result.abort_reason
    assert result.brief.emails[0].next_step_url == signup
    assert result.emails[0].call_to_action == "Create an account"
    assert provider.calls_by_role["strategist"] == (2 if repair_first else 1)
    if catalogued:
        assert "[signup] Create an account" in provider.requests_for("strategist")[0].system_prompt
    assert f"Create an account → {signup}" in provider.requests_for("claim_reviewer")[0].system_prompt


@pytest.mark.asyncio
async def test_a_captured_route_does_not_approve_an_unsupported_payoff():
    _, artifacts, policy = inputs()
    homepage = "https://example.com/"
    signup = homepage + "signup"
    artifacts.offer.calls_to_action = []
    plan = json.loads(campaign_brief(1))
    plan["emails"][0].update(action_id="", next_step_url=signup,
                             call_to_action="Create an account", next_step_value="Create an account")
    request = CampaignRequest(name="Acquisition", request="Write one acquisition email.",
        intent=CampaignIntent(objective="acquisition", own_offer_acquisition=True), product_url=homepage)
    provider = RoleScriptedProvider({"strategist": json.dumps(plan),
        "email_writer": email_draft(body="Guaranteed sales from your first email.", cta="Create an account")})
    provider.review("No source establishes guaranteed sales.")
    result = await EmailCampaignPipeline(session=make_session(provider),
        knowledge=FakeKnowledgeGateway(documents=[Document(id="home", title="Home", source=homepage,
            content=f"[Create an account]({signup})")], compiled=artifacts),
        policy=policy.model_copy(update={"max_revisions": 0})).run(request)
    assert provider.calls_by_role["strategist"] == 1
    assert provider.calls_by_role["claim_reviewer"] >= 1
    assert not result.emails


@pytest.mark.asyncio
async def test_guided_acquisition_explores_diverse_sources_and_keeps_combined_proof():
    _, artifacts, policy = inputs()
    artifacts.evidence.entries.extend(
        Evidence(id=f"CHANGE{i:02}", kind=EvidenceKind.FEATURE,
                 claim="Acquisition email for prospective customers",
                 verbatim="Acquisition email for prospective customers",
                 source="https://example.com/changelog")
        for i in range(40)
    )
    facts = [
        Evidence(id=f"FEATURE{i}", kind=EvidenceKind.FEATURE, claim=feature,
                 verbatim=feature, source=f"https://example.com/features/{i}")
        for i, feature in enumerate([
            "Generate a release summary from a merged branch.",
            "Edit the draft before publication.",
            "Share a private preview link.",
            "Export a plain-text version.",
        ])
    ]
    artifacts.evidence.entries.extend(facts)
    opportunities = [
        {"buyer_situation": f"A possible situation {i}", "reader_benefit": fact.claim,
         "evidence_ids": [fact.id]}
        for i, fact in enumerate(facts)
    ]
    plan = json.loads(campaign_brief(1, acquisition_opportunities=[
        *opportunities, {"buyer_situation": "Unknown", "reader_benefit": "Unsupported",
                         "evidence_ids": ["FEATURE0", "MISSING"]},
    ]))
    proof = [fact.id for fact in facts]
    plan["emails"][0].update(evidence_ids=proof, value_case={
        "buyer_situation": "A partner wants to preview the release notes before launch.",
        "reader_benefit": "Prepare and share the release notes for review before publishing.",
        "evidence_ids": proof,
    })
    request = CampaignRequest(name="Acquisition", request="Write an acquisition email for prospective customers.",
                              intent=CampaignIntent(objective="acquisition", own_offer_acquisition=True))
    provider = RoleScriptedProvider({"strategist": json.dumps(plan), "email_writer": email_draft()})
    result = await EmailCampaignPipeline(session=make_session(provider),
        knowledge=FakeKnowledgeGateway(compiled=artifacts), policy=policy).run(request)

    assert len(result.emails) == 1, result.abort_reason
    assert len(result.brief.acquisition_opportunities) == 4
    assert result.brief.emails[0].value_case.evidence_ids == proof
    strategy = provider.requests_for("strategist")[0].system_prompt
    writer = provider.requests_for("email_writer")[0].system_prompt
    assert all(fact.verbatim in strategy and fact.verbatim in writer for fact in facts)
    assert "Possible buying situation (illustration, never a fact about the recipient): A partner" in writer
    assert dict(provider.calls_by_role) == {"strategist": 1, "email_writer": 1, "claim_reviewer": 1, "blind_reader": 1}


@pytest.mark.parametrize("read", [READ_PASS, READ_FAIL])
@pytest.mark.asyncio
async def test_direct_buys_a_source_review_even_when_reader_does_not_like_it(read):
    request, artifacts, policy = inputs()
    provider = RoleScriptedProvider({"email_writer": email_draft(), "blind_reader": read})
    result = await EmailCampaignPipeline(session=make_session(provider),
        knowledge=FakeKnowledgeGateway(compiled=artifacts), policy=policy).run(request)
    assert len(result.emails) == 1
    assert result.brief.strategy_mode == "direct"
    assert result.brief.emails[0].next_step_url == "https://example.com/start"
    assert dict(provider.calls_by_role) == {"email_writer": 1, "claim_reviewer": 1, "blind_reader": 1}
    estimate = forecast(policy, parse_contract(request.request), knowledge_reused=True, direct_eligible=True)
    assert estimate.low == 3 and estimate.high == 4
    if read == READ_FAIL:
        assert result.status == "degraded"


@pytest.mark.asyncio
async def test_missing_essential_proof_uses_the_existing_revision_and_prefers_restored_draft():
    _, artifacts, policy = inputs()
    plan = json.loads(campaign_brief(1))
    plan["emails"][0].update(evidence_ids=[], value_case={
        "reader_benefit": "Get a release note quickly.", "evidence_ids": ["E1"],
        "essential_proofs": [{"evidence_ids": ["E1"], "purpose": "show how quickly a draft appears"}],
    })
    provider = RoleScriptedProvider({"strategist": json.dumps(plan)})
    provider.push("email_writer", email_draft(body="Notewright drafts release notes."), email_draft())
    for missing in (["E1", "UNKNOWN"], []):
        provider.push("claim_reviewer", json.dumps({
            "verdict": "supported", "claims": [], "findings": [], "summary": "Reviewed",
            "missing_essential_proof_ids": missing,
        }))
    request = CampaignRequest(name="Acquisition", request="Write one email to win new customers.",
                              intent=CampaignIntent(objective="acquisition", own_offer_acquisition=True))
    result = await EmailCampaignPipeline(session=make_session(provider),
        knowledge=FakeKnowledgeGateway(compiled=artifacts), policy=policy).run(request)

    assert len(result.emails) == 1, result.abort_reason
    outcome = result.outcomes[0]
    assert outcome.versions[0].gates.passed and outcome.versions[0].missing_essential_proof
    assert outcome.best.attempt == 2 and not outcome.best.missing_essential_proof
    assert "nine seconds" in result.emails[0].body
    assert provider.calls_by_role["claim_reviewer"] == 2
    assert provider.calls_by_role["strategist"] == 1


def test_ambiguous_action_never_uses_list_order_and_fixed_destination_must_match():
    request, artifacts, policy = inputs()
    artifacts.offer.calls_to_action.append(CallToAction(label="Read docs", url="https://example.com/docs"))
    assert direct_brief(request, artifacts, parse_contract(request.request), policy) is None
    chosen = direct_brief(replace(request, cta_url="https://example.com/docs"), artifacts,
                          parse_contract(request.request), policy)
    assert chosen.emails[0].call_to_action == "Read docs"
    assert direct_brief(replace(request, cta_url="https://unlicensed.example"), artifacts,
                        parse_contract(request.request), policy) is None


@pytest.mark.asyncio
async def test_acquisition_rechecks_an_invalid_citation_without_rewriting_the_email():
    _, artifacts, policy = inputs()
    request = CampaignRequest(
        name="Acquisition", request="Write one email to win new customers.",
        intent=CampaignIntent(objective="acquisition", own_offer_acquisition=True),
    )
    evidence = artifacts.evidence.entries[0]
    provider = RoleScriptedProvider({
        "strategist": campaign_brief(1),
        "email_writer": email_draft(body=evidence.claim),
    })
    for source_id in ("unknown", evidence.id):
        provider.push("claim_reviewer", json.dumps({
            "verdict": "supported", "summary": "Reviewed", "findings": [],
            "claims": [{
                "text": evidence.claim, "status": "supported", "explanation": "Quoted in the source.",
                "citations": [{"source_id": source_id, "quote": evidence.verbatim}],
            }],
        }))
    result = await EmailCampaignPipeline(session=make_session(provider),
        knowledge=FakeKnowledgeGateway(compiled=artifacts), policy=policy).run(request)
    assert len(result.emails) == 1, result.abort_reason
    assert provider.calls_by_role["email_writer"] == 1
    assert provider.calls_by_role["claim_reviewer"] == 2
    [version] = result.outcomes[0].versions
    assert version.gates.passed


@pytest.mark.asyncio
async def test_citation_repair_keeps_the_factual_rewrite_available():
    _, artifacts, policy = inputs()
    request = CampaignRequest(
        name="Acquisition", request="Write one email to win new customers.",
        intent=CampaignIntent(objective="acquisition", own_offer_acquisition=True),
    )
    evidence = artifacts.evidence.entries[0]
    invented = "Notewright saves 987 hours each week."
    provider = RoleScriptedProvider({"strategist": campaign_brief(1)})
    provider.push("email_writer", email_draft(body=invented), email_draft(body=evidence.claim))
    for text, status, citations in [
        (invented, "supported", [{"source_id": "unknown", "quote": evidence.verbatim}]),
        (invented, "unsupported", []),
        (evidence.claim, "supported", [{"source_id": evidence.id, "quote": evidence.verbatim}]),
    ]:
        provider.push("claim_reviewer", json.dumps({
            "verdict": "supported" if status == "supported" else "revise",
            "summary": "Checked against sources.", "findings": [],
            "claims": [{"text": text, "status": status,
                        "explanation": "Checked the literal source.", "citations": citations}],
        }))
    result = await EmailCampaignPipeline(session=make_session(provider),
        knowledge=FakeKnowledgeGateway(compiled=artifacts), policy=policy).run(request)
    assert len(result.emails) == 1, result.abort_reason
    first, second = result.outcomes[0].versions
    assert first.gates.blocking and second.gates.passed
    assert invented not in second.email.body
    assert provider.calls_by_role["email_writer"] == 2
    assert provider.calls_by_role["claim_reviewer"] == 3


@pytest.mark.parametrize("change", [
    {"request": "Write exactly two activation emails"},
    {"intent": CampaignIntent(objective="acquisition")},
    {"intent": None},
])
def test_auto_preserves_planning_for_complex_or_legacy_jobs(change):
    request, artifacts, policy = inputs()
    request = replace(request, **change)
    assert direct_brief(request, artifacts, parse_contract(request.request), policy) is None


@pytest.mark.asyncio
async def test_direct_still_blocks_unlicensed_numbers():
    request, artifacts, policy = inputs()
    provider = RoleScriptedProvider({"email_writer": email_draft(body="Notewright writes release notes and saves 987 hours each week."), "blind_reader": READ_PASS})
    provider.review("The claimed 987 hours saved each week has no source.")
    result = await EmailCampaignPipeline(session=make_session(provider),
        knowledge=FakeKnowledgeGateway(compiled=artifacts), policy=policy).run(request)
    assert not result.emails
    assert result.status == "failed"


def test_unknown_compilation_keeps_a_conservative_forecast():
    request, _, policy = inputs()
    estimate = forecast(policy, parse_contract(request.request), material_chars=1000, direct_eligible=None)
    assert estimate.low == estimate.compile_low + 3
    assert estimate.high > estimate.low


def test_direct_requires_agreement_with_user_action_and_a_destination():
    request, artifacts, policy = inputs()
    request = replace(request, intent=request.intent.model_copy(update={"desired_action": "Read pricing"}))
    assert direct_brief(request, artifacts, parse_contract(request.request), policy) is None
    request = replace(request, intent=request.intent.model_copy(update={"desired_action": "Start the trial"}))
    assert direct_brief(request, artifacts, parse_contract(request.request), policy) is not None
    artifacts.offer.calls_to_action[0].url = None
    assert direct_brief(request, artifacts, parse_contract(request.request), policy) is None


def test_reused_action_id_with_conflicting_destinations_is_ambiguous():
    request, artifacts, policy = inputs()
    artifacts.offer.calls_to_action[0].id = "duplicated"
    artifacts.offer.calls_to_action.append(CallToAction(id="duplicated", label="Start the trial", url="https://example.com/other"))
    assert direct_brief(request, artifacts, parse_contract(request.request), policy) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("repair", [False, True])
async def test_focused_activation_writes_and_checks_once_with_one_optional_repair(repair):
    request, artifacts, policy = inputs()
    request = replace(request, cta_url="https://example.com/start")
    provider = RoleScriptedProvider({"email_writer": email_draft()})
    if repair:
        provider.review("The free-tier promise is unsupported.", "")
        provider.push("email_writer", email_draft(), email_draft().replace(
            "PS: The free tier stays free after the trial ends.\n", "",
        ))
    result = await EmailCampaignPipeline(
        session=make_session(provider), knowledge=FakeKnowledgeGateway(compiled=artifacts), policy=policy,
    ).run(request)
    assert result.status == "completed", result.abort_reason
    assert not result.report.reads_expected
    count = 2 if repair else 1
    assert dict(provider.calls_by_role) == {"email_writer": count, "claim_reviewer": count}
    assert result.outcomes[0].best.gates.semantic_review["approved"]
    assert result.outcomes[0].best.attempt == count


@pytest.mark.asyncio
@pytest.mark.parametrize("supported", [False, True])
async def test_required_fact_is_checked_before_the_writer_and_carries_its_source(supported):
    request, artifacts, policy = inputs()
    url = "https://docs.example.com/import"
    quote = "Trial workspaces can import CSV files."
    request = replace(
        request, cta_url="https://example.com/start", product_url="https://example.com",
        intent=request.intent.model_copy(update={
            "required_fact": "Can trial workspaces import CSV files?", "required_source_url": url,
        }),
    )
    knowledge = FakeKnowledgeGateway(
        compiled=artifacts, documents=[Document(id="docs", title="CSV import", source=url, content=quote)],
    )
    answer = ('{"claims":[{"source_id":"S1","kind":"feature","claim":"' + quote
              + '","verbatim":"' + quote + '"}],"note":""}') if supported else '{"claims":[],"note":"Trial eligibility is missing."}'
    provider = RoleScriptedProvider({"material_research_synthesis": answer, "email_writer": email_draft()})
    result = await EmailCampaignPipeline(session=make_session(provider), knowledge=knowledge, policy=policy).run(request)
    assert provider.requests[0].template == "material_research_synthesis"
    if supported:
        assert result.status == "completed", result.abort_reason
        assert result.brief.emails[0].evidence_ids == ["R1"]
        assert result.artifacts.evidence.get("R1").source == url
    else:
        assert "Trial eligibility is missing." in result.abort_reason
        assert dict(provider.calls_by_role) == {"material_researcher": 1}
