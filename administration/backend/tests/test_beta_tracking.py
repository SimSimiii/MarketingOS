from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.models.agent_execution import AgentExecution
from app.models.background_job import BackgroundJob
from app.models.beta_export import BetaExport
from app.models.beta_feedback import BetaFeedback
from app.models.beta_invitation import BetaInvitation
from app.models.brand import Brand
from app.models.campaign import Campaign
from app.models.campaign_execution import CampaignExecution
from app.models.email_revision import EmailRevision
from app.models.enums import AdminRole, AssetType, ExecutionStatus, UserStatus
from app.models.generated_asset import GeneratedAsset
from app.models.user import User


def test_beta_tracking_uses_real_milestones_and_counts_distinct_campaigns(client, session, sign_in):
    accepted = datetime.now(UTC) - timedelta(hours=2)
    user = User(email="tracked@example.com", full_name="Pilot tester", password_hash="unused", monthly_run_quota=8, runs_used=3)
    invited = User(email="pending@example.com", password_hash="unused", status=UserStatus.PENDING, monthly_run_quota=8)
    ordinary = User(email="ordinary@example.com", password_hash="unused")
    session.add_all([user, invited, ordinary])
    session.flush()
    session.add_all([
        BetaInvitation(user_id=user.id, accepted_at=accepted, created_at=accepted - timedelta(minutes=10), expires_at=accepted + timedelta(days=7)),
        BetaInvitation(user_id=invited.id, created_at=accepted, expires_at=accepted + timedelta(days=7)),
    ])
    session.flush()
    brand = Brand(owner_id=user.id, name="Pilot brand", created_at=accepted + timedelta(minutes=3))
    session.add(brand)
    session.flush()
    first_campaign = Campaign(owner_id=user.id, brand_id=brand.id, name="First", request="One acquisition email", created_at=accepted + timedelta(minutes=10))
    session.add(first_campaign)
    session.flush()
    prep = BackgroundJob(brand_id=brand.id, owner_id=user.id, action="launch_first_campaign", category="local_first_campaign", active=False,
                         created_at=accepted + timedelta(minutes=5), completed_at=accepted + timedelta(minutes=10),
                         status={"state": "done", "campaign_id": str(first_campaign.id), "input_tokens": 120, "output_tokens": 80, "cost_usd": 0.12})
    failed = CampaignExecution(campaign_id=first_campaign.id, status=ExecutionStatus.FAILED,
                               created_at=accepted + timedelta(minutes=12), completed_at=accepted + timedelta(minutes=15),
                               total_input_tokens=20, total_output_tokens=10, estimated_cost_usd=0.01)
    first = CampaignExecution(campaign_id=first_campaign.id, status=ExecutionStatus.COMPLETED,
                              created_at=accepted + timedelta(minutes=20), started_at=accepted + timedelta(minutes=20),
                              completed_at=accepted + timedelta(minutes=30), total_input_tokens=500, total_output_tokens=100,
                              estimated_cost_usd=0.20, result={"report": {"delivered": 1, "promised": 1, "emails": [{"clean": True}]}})
    session.add_all([prep, failed, first])
    session.flush()
    writer = AgentExecution(campaign_execution_id=first.id, agent_id="email_writer", agent_name="Writer", sequence_order=1, status=ExecutionStatus.COMPLETED)
    session.add(writer)
    session.flush()
    asset = GeneratedAsset(campaign_execution_id=first.id, agent_execution_id=writer.id, asset_type=AssetType.EMAIL,
                           title="Private subject", content="Private email body", created_at=first.completed_at, position=1)
    session.add(asset)
    session.flush()
    session.add_all([
        BetaExport(id=uuid4(), user_id=user.id, execution_id=first.id, asset_id=asset.id, method="download_text",
                   review_pending=True, created_at=accepted + timedelta(minutes=32)),
        BetaExport(id=uuid4(), user_id=user.id, execution_id=first.id, asset_id=asset.id, method="copy_body",
                   review_pending=False, created_at=accepted + timedelta(minutes=33)),
        BetaFeedback(user_id=user.id, execution_id=first.id, asset_id=asset.id, email_version="b" * 64,
                     usability="needs_changes", paid_interest="maybe", improvement="Clearer opening", submitted_at=accepted + timedelta(minutes=34)),
        EmailRevision(asset_id=asset.id, campaign_execution_id=first.id, instruction="Tighten", state="accepted", input_tokens=12, output_tokens=8),
        CampaignExecution(campaign_id=first_campaign.id, status=ExecutionStatus.FAILED, created_at=accepted + timedelta(minutes=35)),
    ])
    session.commit()

    access = sign_in(AdminRole.SUPPORT)
    endpoint = "/api/beta-tracking"
    response = client.get(endpoint, headers=access)
    assert response.status_code == 200, response.text
    rows = {row["email"]: row for row in response.json()["testers"]}
    assert set(rows) == {user.email, invited.email}
    assert rows[invited.email]["access"] == "invited"
    assert rows[invited.email]["first_email_at"] is None
    assert rows[invited.email]["estimated_model_cost_usd"] is None
    row = rows[user.email]
    assert row["access"] == "active"
    assert row["preparation_state"] == "brief_ready" and row["first_email_state"] == "ready"
    assert row["downloads"] == 1 and row["copies"] == 1
    assert row["draft_exports"] == 1 and row["unknown_exports"] == 0
    assert row["first_ready_export_at"] > row["first_export_at"]
    assert row["feedback"]["paid_interest"] == "maybe"
    assert row["second_campaign_at"] is None  # a failed attempt and a restart of the same campaign do not count
    assert row["activation_seconds"] == 600
    assert row["first_email_seconds"] == 1800 and row["preparation_to_email_seconds"] == 1500
    assert row["generation_seconds"] == 600
    assert row["jobs_used"] == 3 and row["job_limit"] == 8
    assert row["recorded_tokens"] == 850 and row["estimated_model_cost_usd"] == 0.33
    assert row["missing_cost_receipts"] == 1
    assert "Private email body" not in response.text and "Private subject" not in response.text

    second = Campaign(owner_id=user.id, brand_id=brand.id, name="Second", request="New email", created_at=accepted + timedelta(minutes=40))
    session.add(second)
    session.flush()
    session.add(CampaignExecution(campaign_id=second.id, status=ExecutionStatus.RUNNING, created_at=accepted + timedelta(minutes=41)))
    session.commit()
    row = next(row for row in client.get(endpoint, headers=access).json()["testers"] if row["email"] == user.email)
    assert row["second_campaign_at"] and row["second_campaign_state"] == "writing"
