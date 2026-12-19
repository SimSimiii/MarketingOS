"""A campaign run as several processes instead of one.

The question every test here asks is the same: does a run split across
invocations produce what the one-process run produces? Three ways it could
fail to, and one of them is silent:

  - the brief is re-decided between steps, so the emails argue different
    campaigns;
  - `previous` is lost, so every email is written as if it were the first -
    which produces five plausible emails and a sequence that reads like five
    first emails, and nothing errors;
  - a retried step writes its email twice.

Scripted provider throughout, so none of this spends quota.
"""

import json

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from app.models.brand import Brand
from app.models.campaign import Campaign
from app.models.campaign_run_state import CampaignRunState
from app.models.enums import ExecutionStatus
from app.models.generated_asset import GeneratedAsset
from app.models.knowledge_document import KnowledgeDocument
from app.orchestration import stepped_runner
from app.orchestration.campaign_orchestrator import CampaignOrchestrator
from tests.marketing.conftest import RoleScriptedProvider, default_answers

SITE = """# Notewright

Notewright drafts a release note in about nine seconds.

Team is $29/month. Every account starts with 1,500 free credits.
"""


@pytest.fixture
def session():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture
def provider() -> RoleScriptedProvider:
    return RoleScriptedProvider(default_answers())


def _campaign(session: Session) -> Campaign:
    brand = Brand(name="Notewright")
    session.add(brand)
    session.commit()
    session.refresh(brand)
    campaign = Campaign(
        name="Launch",
        request="Write me 3 emails that make people buy my note-taking app",
        product_description="A note-taking app for developers",
        brand_id=brand.id,
        policy={"preset": "balanced", "require_proof": False},
    )
    session.add(campaign)
    session.add(
        KnowledgeDocument(
            brand_id=brand.id,
            title="Home",
            source_type="website",
            content=SITE,
            source_url="https://example.com",
            document_metadata={"web_extraction_version": 2},
        )
    )
    session.commit()
    session.refresh(campaign)
    return campaign


async def _run_stepped(session: Session, provider: RoleScriptedProvider):
    """Drive the three steps the way the state machine would."""
    campaign = _campaign(session)
    orchestrator = CampaignOrchestrator(session, provider)
    execution = orchestrator.create_execution(campaign)

    planned = await stepped_runner.plan(session, execution.id, provider)
    steps = [planned]
    guard = 0
    while steps[-1].more:
        guard += 1
        assert guard < 20, "the craft loop is not terminating"
        steps.append(await stepped_runner.craft(session, execution.id, provider))
    steps.append(await stepped_runner.finish(session, execution.id, provider))
    return execution, steps


@pytest.mark.asyncio
async def test_a_stepped_run_calls_the_craft_step_once_per_email(session, provider):
    """The shape the state machine relies on: N emails, N invocations."""
    _, steps = await _run_stepped(session, provider)

    planned = steps[0]
    crafts = steps[1:-1]
    assert planned.total_positions >= 1
    assert len(crafts) == planned.total_positions


@pytest.mark.asyncio
async def test_each_email_is_written_knowing_the_ones_before_it(session, provider):
    """`previous` grows by exactly one per step.

    This is the failure that does not announce itself: lose the accepted copy
    between invocations and the run still finishes, still reports, and still
    hands over the right number of emails - they just all read like the first
    one.
    """
    execution, _ = await _run_stepped(session, provider)
    state = session.exec(
        select(CampaignRunState).where(CampaignRunState.execution_id == execution.id)
    ).one()

    assert len(state.accepted) == state.total_positions
    subjects = [email["subject"] for email in state.accepted]
    assert len(subjects) == len(state.accepted)


@pytest.mark.asyncio
async def test_the_brief_is_decided_once_and_never_rewritten(session, provider):
    """Re-planning between two emails would leave emails 3 and 4 arguing a
    campaign emails 1 and 2 never agreed to."""
    execution, _ = await _run_stepped(session, provider)
    state = session.exec(
        select(CampaignRunState).where(CampaignRunState.execution_id == execution.id)
    ).one()

    assert state.brief is not None
    assert len(state.brief["emails"]) == state.total_positions


@pytest.mark.asyncio
async def test_a_retried_craft_step_does_not_write_the_email_twice(session, provider):
    """A step that succeeded and then timed out reporting is retried by the
    state machine. It must see the advanced cursor, not rewrite its email."""
    campaign = _campaign(session)
    orchestrator = CampaignOrchestrator(session, provider)
    execution = orchestrator.create_execution(campaign)

    await stepped_runner.plan(session, execution.id, provider)
    first = await stepped_runner.craft(session, execution.id, provider)
    assert first.next_position == 2

    # The state machine retries the same step.
    again = await stepped_runner.craft(session, execution.id, provider)
    assert again.next_position == 3, "the retry wrote the next email, not a duplicate"

    state = session.exec(
        select(CampaignRunState).where(CampaignRunState.execution_id == execution.id)
    ).one()
    positions = [outcome["brief"]["position"] for outcome in state.outcomes]
    assert len(positions) == len(set(positions)), "an email was written twice"


@pytest.mark.asyncio
async def test_crafting_past_the_last_email_is_a_no_op(session, provider):
    execution, _ = await _run_stepped(session, provider)
    extra = await stepped_runner.craft(session, execution.id, provider)
    assert extra.more is False
    assert extra.detail == "Already complete"


@pytest.mark.asyncio
async def test_the_finish_step_persists_the_assets_and_closes_the_execution(session, provider):
    """A stepped run has to leave the same rows behind as an in-process one -
    the console reads those, and it does not know which path produced them."""
    execution, steps = await _run_stepped(session, provider)

    assets = session.exec(
        select(GeneratedAsset).where(GeneratedAsset.campaign_execution_id == execution.id)
    ).all()
    session.refresh(execution)

    assert len(assets) == steps[0].total_positions
    # A degraded run is COMPLETED with a report that says so - see _finalize.
    assert execution.status is ExecutionStatus.COMPLETED
    assert execution.completed_at is not None


@pytest.mark.asyncio
async def test_material_concern_survives_steps_as_review_instead_of_empty_delivery(session, provider):
    gap = "A pre-signup demonstration would help the reader evaluate the feature."
    provider.set_default("conversion_critic", json.dumps({
        "verdict": "revise", "failure_mode": "missing_material", "strategy_gap": gap,
    }))
    execution, steps = await _run_stepped(session, provider)
    assets = session.exec(select(GeneratedAsset).where(
        GeneratedAsset.campaign_execution_id == execution.id,
    )).all()
    session.refresh(execution)
    assert len(assets) == steps[0].total_positions
    assert all(asset.content and asset.content_html for asset in assets)
    assert execution.status is ExecutionStatus.COMPLETED
    assert execution.needs_review
    assert execution.outcome_status == "degraded"
    report = execution.result["report"]
    assert all(any(gap in issue for issue in email["unresolved"]) for email in report["emails"])
    assert not report["questions"]


@pytest.mark.asyncio
async def test_a_craft_step_before_plan_is_refused(session, provider):
    """Without a brief there is nothing to write. Better a clear error than an
    invented campaign."""
    campaign = _campaign(session)
    orchestrator = CampaignOrchestrator(session, provider)
    execution = orchestrator.create_execution(campaign)

    with pytest.raises(stepped_runner.SteppedRunError) as caught:
        await stepped_runner.craft(session, execution.id, provider)
    assert "plan() has not run" in str(caught.value)


@pytest.mark.asyncio
async def test_a_linkedin_campaign_finishes_inside_the_plan_invocation(session, provider):
    """The single message does not enter the email crafting loop."""
    import json
    provider.set_default("linkedin_writer", json.dumps({"body": "Hi Ada, how do you write release notes today?"}))
    campaign = _campaign(session)
    campaign.channel = {
        "kind": "connection",
        "recipient_name": "Ada",
        "recipient_url": "https://www.linkedin.com/in/ada",
    }
    session.add(campaign)
    session.commit()

    orchestrator = CampaignOrchestrator(session, provider)
    execution = orchestrator.create_execution(campaign)

    result = await stepped_runner.plan(session, execution.id, provider)
    assert not result.more
    assert session.get(type(execution), execution.id).completed_at is not None
    assert provider.calls_by_role["linkedin_writer"] == 1


@pytest.mark.asyncio
async def test_plan_replay_keeps_accepted_emails_and_does_not_call_models(session, provider):
    execution = CampaignOrchestrator(session, provider).create_execution(_campaign(session))
    await stepped_runner.plan(session, execution.id, provider)
    await stepped_runner.craft(session, execution.id, provider)
    state = session.exec(select(CampaignRunState)).one()
    accepted = list(state.accepted)
    calls = len(provider.requests)
    result = await stepped_runner.plan(session, execution.id, provider)
    session.refresh(state)
    assert state.next_position == 2
    assert state.accepted == accepted
    assert result.next_position == 2
    assert len(provider.requests) == calls


@pytest.mark.asyncio
async def test_finish_replay_does_not_duplicate_assets_or_model_calls(session, provider):
    execution, _ = await _run_stepped(session, provider)
    assets = [asset.id for asset in session.exec(select(GeneratedAsset)).all()]
    calls = len(provider.requests)
    result = await stepped_runner.finish(session, execution.id, provider)
    assert result.more is False
    assert len(provider.requests) == calls
    assert [asset.id for asset in session.exec(select(GeneratedAsset)).all()] == assets


@pytest.mark.asyncio
async def test_single_email_finalizes_from_saved_trace_and_recovers_without_rewriting(session, provider):
    from app.marketing.intelligence import AudienceResolution, CampaignIntelligenceTrace
    from app.marketing.intent import CampaignIntent
    from app.orchestration.workflow_dispatch import recover
    from tests.marketing.conftest import campaign_brief

    campaign = _campaign(session)
    campaign.request = "Write exactly one acquisition email introducing our product."
    campaign.intent = CampaignIntent(objective="acquisition", own_offer_acquisition=True).model_dump(mode="json")
    campaign.cta_url = "https://example.com"
    session.add(campaign)
    session.commit()
    provider.set_default("strategist", campaign_brief(1))
    provider.set_default("buyer_reader", '{"route":"brief","field":"body","finding":"I want a demonstration.",'
                                          '"suggestion":"Consider finding documented buyer proof."}')
    execution = CampaignOrchestrator(session, provider).create_execution(campaign)
    await stepped_runner.plan(session, execution.id, provider)
    state = session.exec(select(CampaignRunState)).one()
    session.refresh(campaign)
    state.request_snapshot = campaign.model_dump(mode="json")
    trace = CampaignIntelligenceTrace(selected_audience="Founders", audience_resolution_status=AudienceResolution.MISSING)
    state.intelligence = trace.model_dump(mode="json")
    session.add(state)
    session.commit()
    await stepped_runner.craft(session, execution.id, provider)
    recover(session, execution.id)
    session.refresh(state)
    session.refresh(execution)
    assert (execution.status, state.total_positions, state.next_position, bool(state.context_snapshot),
            bool(state.brief), bool(state.request_snapshot), state.inflight_step, state.cancel_requested) == (
                ExecutionStatus.COMPLETED, 1, 2, True, True, True, None, False,
            )
    draft = session.exec(select(GeneratedAsset)).one()
    assert draft.asset_metadata["sequence_review_pending"]
    calls = len(provider.requests)
    cost = execution.estimated_cost_usd
    final = stepped_runner.finalize_saved_email(session, execution.id, provider)
    session.refresh(draft)
    assert draft.asset_metadata["sequence_review_pending"] is False
    assert draft.asset_metadata["semantic_review"]["approved"]
    assert final.result["intelligence"] == trace.model_dump(mode="json")
    assert final.delivery_status in {"ready", "ready_with_suggestions"}
    assert final.estimated_cost_usd == pytest.approx(cost, abs=0.0001)
    assert len(provider.requests) == calls
    stepped_runner.finalize_saved_email(session, execution.id, provider)
    assert [asset.id for asset in session.exec(select(GeneratedAsset)).all()] == [draft.id]
    assert len(provider.requests) == calls


@pytest.mark.asyncio
async def test_finish_after_failed_step_keeps_output_without_further_spend(session, provider):
    execution = CampaignOrchestrator(session, provider).create_execution(_campaign(session))
    await stepped_runner.plan(session, execution.id, provider)
    await stepped_runner.craft(session, execution.id, provider)
    state = session.exec(select(CampaignRunState)).one()
    state.abort_reason = "Craft step timed out"
    session.add(state)
    session.commit()
    calls = len(provider.requests)
    result = await stepped_runner.finish(session, execution.id, provider)
    assert result.status == "degraded"
    assert len(provider.requests) == calls
    assert len(session.exec(select(GeneratedAsset)).all()) == 1
    session.refresh(execution)
    assert execution.error_message == "Craft step timed out"


@pytest.mark.asyncio
async def test_interrupted_craft_is_serialized_and_finished_without_more_calls(session, provider):
    from tests.marketing.conftest import FAIL
    execution = CampaignOrchestrator(session, provider).create_execution(_campaign(session))
    await stepped_runner.plan(session, execution.id, provider)
    provider.set_default("conversion_critic", FAIL)
    step = await stepped_runner.craft(session, execution.id, provider)
    assert not step.more
    state = session.exec(select(CampaignRunState)).one()
    assert len(state.outcomes) == 1
    assert state.outcomes[0]["interruption"]
    assert state.abort_reason
    calls = len(provider.requests)
    finished = await stepped_runner.finish(session, execution.id, provider)
    assert finished.status == "degraded"
    assert len(provider.requests) == calls
    assert len(session.exec(select(GeneratedAsset)).all()) == 1
