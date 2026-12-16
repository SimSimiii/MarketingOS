"""Reader value stays attached to its complete evidence through argument changes."""

import pytest

from app.marketing.briefs import (
    ArgumentOption,
    ArgumentPresentation,
    BuyingDecision,
    CampaignBrief,
    DecisionExample,
    EmailBrief,
    EssentialProof,
    PresentationComparison,
    ReplyQuestion,
    ReplyRationale,
    ValueCase,
)
from app.marketing.contract import parse_contract
from app.marketing.gates import GateReport
from app.marketing.intent import CampaignIntent
from app.marketing.reader import PanelRead
from app.marketing.request import CampaignRequest
from app.marketing.strategist import Strategist
from app.marketing.writer import EmailWriter
from tests.marketing.conftest import (
    RoleScriptedProvider,
    artifacts_fixture,
    email_draft,
    make_session,
)
from tests.marketing.test_argument_integrity import tally_case


def value():
    return ValueCase(reader_benefit="Manage book orders and shipping together",
                     mechanism="Calculate shipping fees and receive payments",
                     evidence_ids=["E1", "E2"], decision_conditions=["Small product ranges"])


def test_legacy_brief_needs_no_value_configuration():
    brief = EmailBrief.model_validate({"single_idea": "Existing proposition"})
    assert brief.value_case == ValueCase()
    assert "Reader value to explain" not in brief.render()


def test_argument_pivot_carries_typed_value_without_aliasing():
    alternative = ArgumentOption(single_idea="Books", evidence_ids=["E1", "E2"], value_case=value())
    pivot = EmailBrief(evidence_ids=["E3"]).with_argument(alternative)
    restored = EmailBrief.model_validate_json(pivot.model_dump_json())
    assert restored.primary_argument().value_case == alternative.value_case
    assert "Manage book orders" in pivot.render()
    assert "Small product ranges" in pivot.render()
    pivot.value_case.decision_conditions.append("Changed")
    assert alternative.value_case.decision_conditions == ["Small product ranges"]


@pytest.mark.parametrize("allowed", [set(), {"E1"}, {"E2"}, {"E3"}])
def test_partial_support_does_not_keep_the_full_benefit(allowed):
    assert value().for_evidence(allowed) == ValueCase()
    assert value().render(allowed) == ""


def test_excluded_fact_cannot_support_visible_value():
    brief = EmailBrief(evidence_ids=["E1", "E2"], forbidden_evidence_ids=["E2"], value_case=value())
    assert "Manage book orders" not in brief.render()


def test_decision_example_and_reply_rationale_stay_at_the_assigned_scope():
    planned = ValueCase(
        reader_benefit="Draft release notes",
        evidence_ids=["E1"],
        decision_example=DecisionExample(
            situation="Preparing a release", current_task="Read commits",
            decision_at_stake="Which changes belong in the release notes",
            product_operation="Draft notes from commits", observable_result="A draft to review",
            evidence_ids=["E2"],
        ),
    )
    choice = ArgumentOption(
        evidence_ids=["E1", "E2"], value_case=planned, destination_kind="reply",
        reply_rationale=ReplyRationale(reason_to_answer="Identify who reviews a draft", effort="One short answer"),
    )
    brief = EmailBrief().with_argument(choice)
    assert "Which changes belong in the release notes" in brief.render()
    assert "Identify who reviews a draft" in brief.render()
    narrowed = brief.model_copy(update={"forbidden_evidence_ids": ["E2"], "destination_kind": "web"})
    assert "Draft release notes" in narrowed.render()
    assert "Which changes belong in the release notes" not in narrowed.render()
    assert "Identify who reviews a draft" not in narrowed.render()


@pytest.mark.parametrize("selected", [frozenset({"E1"}), frozenset({"E1", "E2"})])
def test_selected_value_can_reference_proof_omitted_from_main_assignment(selected):
    planned = ValueCase(reader_benefit="Draft release notes before deciding whether to subscribe.",
                        evidence_ids=["E1", "E2"])
    campaign = CampaignBrief(emails=[EmailBrief(evidence_ids=["E1"], value_case=planned)])
    result = Strategist(None)._normalize(
        campaign, parse_contract("Write 1 email"), artifacts_fixture(),
        intent=CampaignIntent(objective="acquisition", own_offer_acquisition=True),
        selected_evidence=selected,
    )
    [email] = result.emails
    expected = planned if "E2" in selected else ValueCase()
    assert email.value_case == expected


def test_selected_presentation_and_differentiator_keep_their_evidence():
    comparison = PresentationComparison(
        selected_form="missed_benefit",
        selection_reason="Shows why the buyer should keep a specific detail",
        candidates=[
            ArgumentPresentation(form="risk", opening="Show the risk", buyer_gain="Avoid rework",
                                 evidence_ids=["E1"], next_step="Reply about review"),
            ArgumentPresentation(form="missed_benefit", opening="Show the lost selling detail",
                                 buyer_gain="Keep material offer details", evidence_ids=["E2"],
                                 next_step="Reply about keeping or cutting a detail"),
        ],
    )
    planned = ValueCase(
        reader_benefit="Keep documented selling details", evidence_ids=["E1"],
        buying_decision=BuyingDecision(current_alternative="a manual check",
                                       tradeoff="a detail may be dropped while looking for its source",
                                       reason_to_choose="Review it against the offer documents"),
        primary_differentiator=EssentialProof(evidence_ids=["E2"], purpose="Show the compiled offer reference"),
        presentation=comparison,
    )
    campaign = CampaignBrief(emails=[EmailBrief(evidence_ids=["E1"], value_case=planned)])
    [email] = Strategist(None)._normalize(
        campaign, parse_contract("Write 1 email"), artifacts_fixture(),
        intent=CampaignIntent(objective="acquisition", own_offer_acquisition=True),
        selected_evidence=frozenset({"E1", "E2"}),
    ).emails
    rendered = email.render(for_writer=True)
    assert "a manual check" in rendered
    assert "Show the lost selling detail" in rendered
    assert "Show the risk" not in rendered
    assert "Primary differentiator [E2]" in rendered
    restricted = email.model_copy(update={"forbidden_evidence_ids": ["E2"]}).render(for_writer=True)
    assert "a manual check" in restricted
    assert "Show the lost selling detail" not in restricted
    assert "Show the risk" not in restricted
    assert "Primary differentiator" not in restricted


def test_reply_rationale_shows_the_decision_for_the_chosen_question_only():
    question = ReplyQuestion(
        question="Would you cut the claim or check the source?",
        reader_interest="Recognize a recurring review choice", effort="One short answer",
        decision_advanced="Whether checking the source would preserve a selling point",
        intent="choice",
    )
    brief = EmailBrief(
        destination_kind="reply", call_to_action=question.question,
        reply_rationale=ReplyRationale(reason_to_answer=question.reader_interest,
                                      effort=question.effort, candidates=[question]),
    )
    assert question.decision_advanced in brief.render(for_writer=True)
    brief.call_to_action = "Who approves the draft?"
    assert question.decision_advanced not in brief.render(for_writer=True)


def test_distinct_later_argument_keeps_its_shared_mechanism_dependency():
    campaign = CampaignBrief(emails=[
        EmailBrief(position=1, single_idea="Introduce the workflow", evidence_ids=["E1"]),
        EmailBrief(position=2, single_idea="Evaluate a plan for that workflow",
                   evidence_ids=["E1", "E2"], value_case=value()),
    ])
    result = Strategist(None)._normalize(
        campaign, parse_contract("Write 2 emails"), artifacts_fixture(),
    )
    assert result.emails[1].evidence_ids == ["E1", "E2"]
    assert result.emails[1].value_case == value()
    assert "Manage book orders" in result.emails[1].render()


def test_repaired_unsupported_argument_discards_dependent_value():
    artifacts, _, _, context, brief = tally_case()
    brief.emails[0].value_case = ValueCase(reader_benefit="No maintenance required",
                                         evidence_ids=["E21", "E33"])
    result = Strategist(None)._normalize(brief, parse_contract("Write 1 email"), artifacts, context)
    assert result.emails[0].value_case == ValueCase()
    assert "No maintenance required" not in result.render()


@pytest.mark.asyncio
async def test_draft_rewrite_and_user_adjustment_keep_value_and_conditions():
    provider = RoleScriptedProvider().set_default("email_writer", email_draft())
    brief = EmailBrief(evidence_ids=["E1", "E2"], value_case=value())
    writer = EmailWriter(make_session(provider))
    args = {"brief": brief, "campaign": CampaignBrief(emails=[brief]),
            "request": CampaignRequest(name="Value", request="Write one acquisition email"),
            "artifacts": artifacts_fixture(), "previous": []}
    draft = await writer.draft(**args)
    revised = await writer.revise(draft=draft, gates=GateReport(), read=PanelRead(), **args)
    await writer.adjust(draft=revised, instruction="Shorter", **args)
    requests = provider.requests_for("email_writer")
    assert len(requests) == 3
    for request in requests:
        assert "Manage book orders and shipping together" in request.system_prompt
        assert "Calculate shipping fees and receive payments" in request.system_prompt
        assert "Small product ranges" in request.system_prompt
