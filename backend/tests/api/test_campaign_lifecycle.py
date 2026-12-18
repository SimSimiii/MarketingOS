"""HTTP coverage for the campaign lifecycle and execution-control surfaces
(archive/delete/duplicate/policy/cancel/restart) that sit around the core
"ask for copy, get copy" flow already covered by test_campaign_flow.py."""

import asyncio
import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlmodel import Session, select

from app.ai.base import ProviderCallError
from app.ai.factory import get_ai_provider
from app.main import app
from app.models.agent_execution import AgentExecution
from app.models.campaign_execution import CampaignExecution
from app.models.execution_log import ExecutionLog
from app.models.generated_asset import GeneratedAsset
from app.models.knowledge_artifacts import KnowledgeArtifactSet
from app.models.knowledge_document import KnowledgeDocument
from tests.api.conftest import await_terminal_status, create_campaign
from tests.marketing.conftest import RoleScriptedProvider, campaign_brief, email_draft


def test_archived_campaigns_are_hidden_by_default_and_visible_on_request(client: TestClient):
    campaign = create_campaign(client)

    archived = client.post(f"/api/campaigns/{campaign['id']}/archive")
    assert archived.status_code == 200, archived.text
    assert archived.json()["status"] == "archived"
    assert archived.json()["archived_at"] is not None

    assert campaign["id"] not in [c["id"] for c in client.get("/api/campaigns").json()]
    assert campaign["id"] in [
        c["id"] for c in client.get("/api/campaigns?include_archived=true").json()
    ]

    unarchived = client.post(f"/api/campaigns/{campaign['id']}/unarchive")
    assert unarchived.json()["status"] == "active"
    assert unarchived.json()["archived_at"] is None
    assert campaign["id"] in [c["id"] for c in client.get("/api/campaigns").json()]


def test_deleting_a_campaign_removes_it(client: TestClient):
    campaign = create_campaign(client)

    deleted = client.delete(f"/api/campaigns/{campaign['id']}")
    assert deleted.status_code == 204

    assert client.get(f"/api/campaigns/{campaign['id']}").status_code == 404
    assert campaign["id"] not in [c["id"] for c in client.get("/api/campaigns").json()]


class _SlowFirstCallProvider(RoleScriptedProvider):
    """A scripted provider resolves synchronously, so a background run can
    finish before the very next HTTP call even lands - too fast to prove
    anything about "while it's still running". Stalling the first call gives
    the test a real window in which the run is guaranteed still in flight."""

    async def generate(self, request):
        if not self.requests:
            await asyncio.sleep(0.3)
        return await super().generate(request)


def test_cannot_delete_a_campaign_with_a_run_in_progress(
    client: TestClient, provider: RoleScriptedProvider
):
    """A background run holds a session and writes rows as it goes - deleting
    the campaign out from under it would corrupt that state."""
    app.dependency_overrides[get_ai_provider] = lambda: _SlowFirstCallProvider(provider.defaults)

    campaign = create_campaign(client)
    started = client.post(f"/api/campaigns/{campaign['id']}/start")
    execution_id = started.json()["id"]
    try:
        response = client.delete(f"/api/campaigns/{campaign['id']}")
        assert response.status_code == 409
    finally:
        # Drain the background run so it doesn't leak into the next test.
        await_terminal_status(client, execution_id)


def test_duplicating_a_campaign_copies_knowledge_but_not_executions(client: TestClient):
    campaign = create_campaign(client)
    client.post(
        "/api/knowledge",
        json={
            "campaign_id": campaign["id"],
            "title": "Brand voice",
            "content": "# Voice\n\nWe write plainly.",
        },
    )
    started = client.post(f"/api/campaigns/{campaign['id']}/start")
    await_terminal_status(client, started.json()["id"])

    duplicate = client.post(f"/api/campaigns/{campaign['id']}/duplicate")
    assert duplicate.status_code == 201, duplicate.text
    clone = duplicate.json()

    assert clone["id"] != campaign["id"]
    assert clone["request"] == campaign["request"]
    assert clone["name"] != campaign["name"]

    clone_knowledge = client.get(f"/api/knowledge?campaign_id={clone['id']}").json()
    assert len(clone_knowledge) == 1
    assert clone_knowledge[0]["title"] == "Brand voice"

    assert client.get(f"/api/campaigns/{clone['id']}/executions").json() == []


def test_deleting_a_campaign_takes_its_runs_assets_logs_and_knowledge_with_it(
    client: TestClient, engine
):
    """The cascade is a bulk delete - prove nothing is orphaned, including the
    knowledge compiled for this campaign alone."""
    campaign = create_campaign(client)
    client.post(
        "/api/knowledge",
        json={"campaign_id": campaign["id"], "title": "Voice", "content": "# Voice\n\nPlain."},
    )
    started = client.post(f"/api/campaigns/{campaign['id']}/start")
    await_terminal_status(client, started.json()["id"])

    with Session(engine) as session:
        assert session.exec(select(GeneratedAsset)).all()  # there was something to cascade
        assert session.exec(select(ExecutionLog)).all()
        assert session.exec(select(KnowledgeArtifactSet)).all()

    assert client.delete(f"/api/campaigns/{campaign['id']}").status_code == 204

    with Session(engine) as session:
        assert session.exec(select(CampaignExecution)).all() == []
        assert session.exec(select(AgentExecution)).all() == []
        assert session.exec(select(GeneratedAsset)).all() == []
        assert session.exec(select(ExecutionLog)).all() == []
        assert session.exec(select(KnowledgeDocument)).all() == []
        assert session.exec(select(KnowledgeArtifactSet)).all() == []


def test_campaign_list_reports_the_status_of_the_latest_run(client: TestClient):
    campaign = create_campaign(client)
    assert client.get("/api/campaigns").json()[0]["last_run_status"] is None

    started = client.post(f"/api/campaigns/{campaign['id']}/start")
    await_terminal_status(client, started.json()["id"])

    listed = client.get("/api/campaigns").json()[0]
    assert listed["last_run_status"] == "completed"
    assert listed["last_run_at"] is not None


@pytest.mark.parametrize("quota", [True, False])
def test_quota_resume_reuses_the_plan_and_draft_without_a_second_model_call(client, provider, monkeypatch, quota):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "ai_billing", "subscription")

    class QuotaProvider(RoleScriptedProvider):
        quota = True

        async def generate(self, request):
            if request.role == "claim_reviewer" and self.quota:
                raise ProviderCallError(
                    "Subscription exhausted" if quota else "Provider disconnected", retryable=False, quota_exhausted=quota,
                    user_message="Try again at 7:39 PM.",
                )
            return await super().generate(request)

    recorded = QuotaProvider(provider.defaults)
    app.dependency_overrides[get_ai_provider] = lambda: recorded
    campaign = create_campaign(client, request="Write exactly one email to introduce my note-taking app.")
    policy = client.put(f"/api/campaigns/{campaign['id']}/policy", json={
        "preset": "fast", "overrides": {"strategy_mode": "planned", "require_proof": False},
    })
    assert policy.status_code == 200, policy.text
    first = client.post(f"/api/campaigns/{campaign['id']}/start", json={"generate_anyway": True}).json()
    stopped = await_terminal_status(client, first["id"])
    assert stopped["status"] == "failed"
    assert stopped["resume_message"]
    assert stopped["resume_role"] == "claim_reviewer"
    assert stopped["quota_resume_message"] == ("Try again at 7:39 PM." if quota else None)
    assert stopped["quota_resume_role"] == ("claim_reviewer" if quota else None)
    timeline = client.get(f"/api/executions/{first['id']}/timeline").json()
    assert timeline["status"] == "failed"
    plan_calls = recorded.calls_by_role["strategist"]
    writer_calls = recorded.calls_by_role["email_writer"]
    assert plan_calls > 0 and writer_calls == 1
    assert "_quota_checkpoint" not in client.get(f"/api/executions/{first['id']}/result").json()["result"]

    retry = client.post(f"/api/executions/{first['id']}/resume")
    assert retry.status_code == 202, retry.text
    paused_again = await_terminal_status(client, retry.json()["id"])
    assert paused_again["resume_role"] == "claim_reviewer"
    assert recorded.calls_by_role["strategist"] == plan_calls
    assert recorded.calls_by_role["email_writer"] == writer_calls

    recorded.quota = False
    resumed = client.post(f"/api/executions/{paused_again['id']}/resume")
    assert resumed.status_code == 202, resumed.text
    finished = await_terminal_status(client, resumed.json()["id"])
    assert finished["status"] == "completed", finished
    assert finished["quota_resume_message"] is None
    assert finished["resume_message"] is None
    assert len(finished["assets"]) == 1
    assert recorded.calls_by_role["strategist"] == plan_calls
    assert recorded.calls_by_role["email_writer"] == writer_calls
    assert recorded.calls_by_role["claim_reviewer"] == 1
    assert client.post(f"/api/executions/{first['id']}/resume").status_code == 409


def test_quota_during_reply_edit_keeps_export_and_resumes_the_saved_edit(client, provider, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "ai_billing", "subscription")

    class QuotaProvider(RoleScriptedProvider):
        quota = True

        async def generate(self, request):
            if request.role == "claim_reviewer" and self.quota and self.calls_by_role["claim_reviewer"] == 1:
                raise ProviderCallError(
                    "Subscription exhausted", retryable=False, quota_exhausted=True,
                    user_message="Try again after the reset.",
                )
            return await super().generate(request)

    recorded = QuotaProvider(provider.defaults)
    original = "How do you write release notes?"
    edited = "Do you use commits to draft release notes?"
    plan = json.loads(campaign_brief(1))
    plan["emails"][0].update(destination_kind="reply", call_to_action=original)
    recorded.set_default("strategist", json.dumps(plan))
    recorded.push("email_writer", email_draft(cta=original), edited)
    recorded.push("buyer_reader", json.dumps({
        "route": "copy", "field": "call_to_action", "finding": "The reader has too much to explain.",
        "suggestion": "Ask about whether commits are used.",
    }), '{"route":"keep","finding":"The specific question can be answered quickly."}')
    app.dependency_overrides[get_ai_provider] = lambda: recorded
    campaign = create_campaign(
        client, request="Write one acquisition email with a reply question about their process.",
        intent={"objective": "acquisition", "own_offer_acquisition": True},
    )
    source = client.post("/api/knowledge", json={
        "campaign_id": campaign["id"], "title": "Product documentation",
        "content": "Notewright drafts release notes from commits so you can review the notes before publishing.",
    })
    assert source.status_code == 201, source.text
    policy = client.put(f"/api/campaigns/{campaign['id']}/policy", json={
        "preset": "fast", "overrides": {"require_proof": False},
    })
    assert policy.status_code == 200
    first = client.post(f"/api/campaigns/{campaign['id']}/start", json={"generate_anyway": True})
    assert first.status_code == 202
    paused = await_terminal_status(client, first.json()["id"])
    assert paused["status"] == "completed"
    assert paused["quota_resume_role"] == "claim_reviewer"
    assert paused["quota_resume_message"] == "Try again after the reset."
    assert original in paused["assets"][0]["content"]
    paid = recorded.calls_by_role.copy()
    assert paid["email_writer"] == 2 and paid["blind_reader"] == 1

    recorded.quota = False
    retry = client.post(f"/api/executions/{paused['id']}/resume")
    assert retry.status_code == 202, retry.text
    finished = await_terminal_status(client, retry.json()["id"])
    assert finished["status"] == "completed"
    assert finished["quota_resume_message"] is None
    assert edited in finished["assets"][0]["content"]
    assert recorded.calls_by_role["strategist"] == paid["strategist"]
    assert recorded.calls_by_role["email_writer"] == paid["email_writer"]
    assert recorded.calls_by_role["claim_reviewer"] == paid["claim_reviewer"] + 1
    assert recorded.calls_by_role["blind_reader"] == paid["blind_reader"] + 1


def test_editorial_only_history_is_ready_with_suggestions():
    from app.models.enums import ExecutionStatus

    email = {"clean": True, "unresolved": ["Editorial note: Tighten the opening."]}
    execution = CampaignExecution(
        campaign_id=uuid4(), status=ExecutionStatus.COMPLETED,
        result={"run_status": "degraded", "report": {"delivered": 1, "promised": 1, "emails": [email]}},
    )
    assert execution.delivery_status == "ready_with_suggestions"
    assert execution.outcome_status == "completed"
    email["unresolved"].append("Verify the setup requirement.")
    assert execution.delivery_status == "correction_required"
    assert execution.outcome_status == "degraded"


def test_cancel_unknown_execution_is_404(client: TestClient):
    response = client.post("/api/executions/00000000-0000-0000-0000-000000000000/cancel")
    assert response.status_code == 404


def test_cancel_an_already_finished_execution_is_409(client: TestClient):
    campaign = create_campaign(client)
    started = client.post(f"/api/campaigns/{campaign['id']}/start")
    execution = await_terminal_status(client, started.json()["id"])
    assert execution["status"] == "completed"

    response = client.post(f"/api/executions/{execution['id']}/cancel")
    assert response.status_code == 409


def test_restart_without_a_prior_run_is_404(client: TestClient):
    campaign = create_campaign(client)
    response = client.post(f"/api/campaigns/{campaign['id']}/restart")
    assert response.status_code == 404


def test_restart_after_a_completed_run_starts_a_new_one(client: TestClient):
    campaign = create_campaign(client)
    started = client.post(f"/api/campaigns/{campaign['id']}/start")
    first = await_terminal_status(client, started.json()["id"])
    assert first["status"] == "completed"

    restarted = client.post(f"/api/campaigns/{campaign['id']}/restart")
    assert restarted.status_code == 202, restarted.text
    assert restarted.json()["id"] != first["id"]
    second = await_terminal_status(client, restarted.json()["id"])
    assert second["status"] == "completed"

    executions = client.get(f"/api/campaigns/{campaign['id']}/executions").json()
    assert len(executions) == 2


def test_a_policy_preset_routes_roles_to_its_overridden_model(
    client: TestClient, provider: RoleScriptedProvider
):
    campaign = create_campaign(client)
    updated = client.put(f"/api/campaigns/{campaign['id']}/policy", json={"preset": "fast"})
    assert updated.status_code == 200, updated.text
    assert updated.json()["policy"]["preset"] == "fast"

    started = client.post(f"/api/campaigns/{campaign['id']}/start")
    execution = await_terminal_status(client, started.json()["id"])
    assert execution["status"] == "completed", execution.get("error_message")

    # Fast uses the current campaign model and saves time through fewer review passes.
    assert provider.requests_for("email_writer")[0].model == "gpt-6.2-sol"
    # ...and it turns the critic off entirely.
    assert provider.calls_by_role["conversion_critic"] == 0


def test_campaign_requires_a_valid_policy_preset(client: TestClient):
    campaign = create_campaign(client)
    response = client.put(
        f"/api/campaigns/{campaign['id']}/policy", json={"preset": "ultra-max-turbo"}
    )
    assert response.status_code == 422

def test_a_campaign_says_what_it_will_cost_before_it_is_run(client: TestClient):
    """The estimate is free and instant - nothing here calls a model - and it
    is the only thing standing between a preset described as "most thorough
    review" and a bill."""
    campaign = create_campaign(client)

    response = client.get(f"/api/campaigns/{campaign['id']}/forecast")
    assert response.status_code == 200, response.text
    forecast = response.json()

    assert forecast["emails"] == 3 and forecast["count_is_explicit"] is True
    assert 0 < forecast["low"] <= forecast["high"]
    assert forecast["knowledge_reused"] is False
    assert forecast["observed_runs"] == 0, "no history yet, so no figure is offered"
    assert forecast["observed_cost_per_email"] == 0


def test_the_forecast_learns_what_runs_actually_cost(client: TestClient):
    """The money beside the call count is not a price list - it is what this
    user's own runs came to, which is why it appears only once there are
    some."""
    campaign = create_campaign(client)
    started = client.post(f"/api/campaigns/{campaign['id']}/start")
    await_terminal_status(client, started.json()["id"])

    forecast = client.get(f"/api/campaigns/{campaign['id']}/forecast").json()
    assert forecast["observed_runs"] >= 1
    # The material has been read once and has not changed, so the next run
    # reads none of it again - which is the single largest saving available
    # and was previously invisible until the receipt arrived.
    assert forecast["knowledge_reused"] is True
    assert forecast["compile_low"] == 0


def test_the_forecast_reads_the_run_history_in_one_query(client: TestClient, engine):
    """The forecast's money figure is the user's own history on this preset,
    so it looks across every campaign they have - and both numbers it prints,
    the run count and the median, describe that same set.

    Asked per campaign, and asked once for each of the two, that is 2N queries
    on a panel the campaign page renders every visit. Pinned at one so it
    stays one whatever N is: this is the check that fails if either the loop
    or the double read comes back.
    """
    campaigns = [create_campaign(client) for _ in range(4)]
    reads: list[str] = []

    @event.listens_for(engine, "before_cursor_execute")
    def _record(conn, cursor, statement, parameters, context, executemany):
        if "FROM campaignexecution" in statement:
            reads.append(statement)

    try:
        response = client.get(f"/api/campaigns/{campaigns[0]['id']}/forecast")
    finally:
        event.remove(engine, "before_cursor_execute", _record)

    assert response.status_code == 200, response.text
    assert len(reads) == 1, f"expected one query over the run history, got {len(reads)}"


def test_a_forecast_for_a_campaign_that_does_not_exist_is_a_404(client: TestClient):
    response = client.get(f"/api/campaigns/{uuid4()}/forecast")
    assert response.status_code == 404


# ------------------------------------------------------------ presentation


def test_the_email_tier_is_stored_where_the_renderer_reads_it(client: TestClient):
    """`_presentation` reads `policy["email_tier"]`, and until a form wrote
    that key every email the system had ever produced came out plain - the
    branded tier was unreachable rather than unwanted."""
    created = client.post(
        "/api/campaigns",
        json={
            "name": "Launch",
            "request": "Write exactly 1 email announcing the launch",
            "product_description": "A note-taking app",
            "email_tier": "branded",
            "cta_url": "https://acme.test/launch",
        },
    )

    assert created.status_code == 201, created.text
    body = created.json()
    assert body["policy"]["email_tier"] == "branded"
    assert body["cta_url"] == "https://acme.test/launch"


def test_changing_the_preset_does_not_reset_the_look(client: TestClient):
    """The policy dict is rebuilt rather than merged on update, so anything
    stored in it that the form does not carry has to be put back by hand."""
    campaign = client.post(
        "/api/campaigns",
        json={
            "name": "Launch",
            "request": "Write exactly 1 email announcing the launch",
            "product_description": "A note-taking app",
            "email_tier": "branded",
        },
    ).json()

    updated = client.put(
        f"/api/campaigns/{campaign['id']}/policy", json={"preset": "fast"}
    )

    assert updated.status_code == 200, updated.text
    assert updated.json()["policy"]["preset"] == "fast"
    assert updated.json()["policy"]["email_tier"] == "branded"


def test_saving_a_model_pin_does_not_reset_the_preset(client: TestClient):
    """The mirror of the test above, and the one that was actually reachable.

    The model picker sends `model_overrides` on its own, carrying neither
    preset nor tier, so rebuilding the policy dict from only what the request
    named moved a `maximum` campaign back to `balanced` - fewer drafts,
    different judges and a smaller budget than the user chose, with nothing on
    screen to say it had happened.
    """
    campaign = client.post(
        "/api/campaigns",
        json={
            "name": "Launch",
            "request": "Write exactly 1 email announcing the launch",
            "product_description": "A note-taking app",
            "policy_preset": "maximum",
            "email_tier": "branded",
        },
    ).json()
    assert campaign["policy"]["preset"] == "maximum"

    updated = client.put(
        f"/api/campaigns/{campaign['id']}/policy",
        json={"model_overrides": {"email_writer": "opus"}},
    )

    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["model_overrides"] == {"email_writer": "opus"}
    assert body["policy"]["preset"] == "maximum"
    assert body["policy"]["email_tier"] == "branded"


def test_changing_the_look_does_not_reset_the_preset(client: TestClient):
    """The tier is the one presentation decision a user changes after seeing a
    run, so it arrives on its own too."""
    campaign = client.post(
        "/api/campaigns",
        json={
            "name": "Launch",
            "request": "Write exactly 1 email announcing the launch",
            "product_description": "A note-taking app",
            "policy_preset": "maximum",
        },
    ).json()

    updated = client.put(
        f"/api/campaigns/{campaign['id']}/policy", json={"email_tier": "branded"}
    )

    assert updated.status_code == 200, updated.text
    assert updated.json()["policy"]["email_tier"] == "branded"
    assert updated.json()["policy"]["preset"] == "maximum"


def test_clearing_the_field_overrides_leaves_the_preset_and_the_look(client: TestClient):
    """`{}` clears the overrides and `None` leaves them alone, the same split
    `model_overrides` already makes - so the two stay distinguishable."""
    campaign = client.post(
        "/api/campaigns",
        json={
            "name": "Launch",
            "request": "Write exactly 1 email announcing the launch",
            "product_description": "A note-taking app",
            "policy_preset": "maximum",
            "email_tier": "branded",
        },
    ).json()
    pinned = client.put(
        f"/api/campaigns/{campaign['id']}/policy",
        json={"overrides": {"max_drafts": 2}},
    )
    assert pinned.json()["policy"]["max_drafts"] == 2

    cleared = client.put(
        f"/api/campaigns/{campaign['id']}/policy", json={"overrides": {}}
    )

    assert cleared.status_code == 200, cleared.text
    policy = cleared.json()["policy"]
    assert "max_drafts" not in policy
    assert policy["preset"] == "maximum"
    assert policy["email_tier"] == "branded"


def test_the_goal_survives_the_round_trip(client: TestClient):
    """The campaign form had no field for this until the strategist's context
    was audited against it, so the create-and-read path was never exercised
    even though both ends had always declared it."""
    created = client.post(
        "/api/campaigns",
        json={
            "name": "Launch",
            "request": "Write exactly 1 email announcing the launch",
            "product_description": "A note-taking app",
            "goals": "trial signups",
        },
    )

    assert created.status_code == 201, created.text
    assert created.json()["goals"] == "trial signups"

    fetched = client.get(f"/api/campaigns/{created.json()['id']}")
    assert fetched.json()["goals"] == "trial signups"


def test_a_campaign_that_asks_for_nothing_stays_plain(client: TestClient):
    campaign = client.post(
        "/api/campaigns",
        json={
            "name": "Cold",
            "request": "Write exactly 1 email to people who have never heard of us",
            "product_description": "A note-taking app",
        },
    ).json()

    assert (campaign["policy"] or {}).get("email_tier") is None
    assert campaign["email_tier"] == "plain"
    assert campaign["cta_url"] is None


def test_a_brand_campaign_that_asks_for_nothing_reports_the_look_it_will_get(
    client: TestClient,
):
    """Nothing is stored - the default follows the brand and the reader - so
    the console is told what will render instead of guessing "plain"."""
    brand_id = client.post("/api/brands", json={"name": "Cabaia"}).json()["id"]

    def create(intent: dict | None) -> dict:
        response = client.post(
            "/api/campaigns",
            json={
                "name": "Acquisition",
                "request": "Write exactly 1 acquisition email for the selected audience",
                "brand_id": brand_id,
                "intent": intent,
            },
        )
        assert response.status_code == 201, response.text
        return response.json()

    to_own_readers = create(None)
    cold = create({"objective": "acquisition", "reader_relationship": "cold"})

    assert (to_own_readers["policy"] or {}).get("email_tier") is None
    assert to_own_readers["email_tier"] == "branded"
    assert cold["email_tier"] == "plain"
    fetched = client.get(f"/api/campaigns/{to_own_readers['id']}").json()
    assert fetched["email_tier"] == "branded"
