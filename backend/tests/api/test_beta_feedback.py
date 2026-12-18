from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlmodel import Session, select

from app.models.agent_execution import AgentExecution
from app.models.beta_feedback import BetaFeedback
from app.models.beta_invitation import BetaInvitation
from app.models.campaign import Campaign
from app.models.campaign_execution import CampaignExecution
from app.models.enums import AssetType, ExecutionStatus
from app.models.generated_asset import GeneratedAsset
from tests.api.test_auth import locked_client, open_signup, register  # noqa: F401


def _email(db: Session, owner: UUID, completed_at: datetime) -> tuple[UUID, UUID]:
    campaign = Campaign(owner_id=owner, name="First acquisition", request="Introduce our service.")
    db.add(campaign)
    db.flush()
    execution = CampaignExecution(campaign_id=campaign.id, status=ExecutionStatus.COMPLETED,
                                  created_at=completed_at, completed_at=completed_at)
    db.add(execution)
    db.flush()
    writer = AgentExecution(campaign_execution_id=execution.id, agent_id="email_writer", agent_name="Writer",
                            sequence_order=1, status=ExecutionStatus.COMPLETED)
    db.add(writer)
    db.flush()
    asset = GeneratedAsset(campaign_execution_id=execution.id, agent_execution_id=writer.id,
                           asset_type=AssetType.EMAIL, title="Our service", content="Subject: Our service\nPreview text: Learn more\n\nHello there.",
                           position=1)
    db.add(asset)
    db.flush()
    return execution.id, asset.id


def test_feedback_is_voluntary_once_per_beta_tester_and_bound_to_the_selected_email(locked_client, engine):  # noqa: F811
    account = register(locked_client, "feedback@example.com")
    owner = UUID(account["user"]["id"])
    headers = {"Authorization": f"Bearer {account['access_token']}"}
    now = datetime.now(UTC)
    with Session(engine) as db:
        db.add(BetaInvitation(user_id=owner, accepted_at=now - timedelta(days=1), expires_at=now + timedelta(days=7)))
        first_id, asset_id = _email(db, owner, now - timedelta(minutes=2))
        second_id, _ = _email(db, owner, now - timedelta(minutes=1))
        db.commit()

    first_url = f"/api/executions/{first_id}/beta-feedback"
    second_url = f"/api/executions/{second_id}/beta-feedback"
    assert locked_client.get(second_url, headers=headers).json() is None
    prompt = locked_client.get(first_url, headers=headers).json()
    assert prompt["asset_id"] == str(asset_id)
    assert prompt["response"] is None
    payload = {"asset_id": str(asset_id), "email_version": prompt["email_version"],
               "usability": "needs_changes", "improvement": "  Make the opening more specific.  ", "paid_interest": "maybe"}
    assert locked_client.post(second_url, headers=headers, json=payload).status_code == 409
    assert locked_client.post(first_url, headers=headers, json={**payload, "paid_interest": "unknown"}).status_code == 422

    # A revision can be selected between the prompt and the answer.
    with Session(engine) as db:
        asset = db.get(GeneratedAsset, asset_id)
        asset.content = asset.content.replace("Hello there.", "A shorter introduction.")
        asset.asset_metadata = {"edited": True}
        db.add(asset)
        db.commit()
    assert locked_client.post(first_url, headers=headers, json=payload).status_code == 409
    payload["email_version"] = locked_client.get(first_url, headers=headers).json()["email_version"]
    response = locked_client.post(first_url, headers=headers, json=payload)
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["improvement"] == "Make the opening more specific."
    assert saved["edited"] is True
    assert saved["usability"] == "needs_changes" and saved["paid_interest"] == "maybe"
    assert locked_client.post(first_url, headers=headers, json=payload).json() == saved
    assert locked_client.get(first_url, headers=headers).json()["response"] == saved
    assert locked_client.get(second_url, headers=headers).json() is None
    with Session(engine) as db:
        assert len(db.exec(select(BetaFeedback)).all()) == 1

    other = register(locked_client, "other@example.com")
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}
    assert locked_client.get(first_url, headers=other_headers).status_code == 404
    assert locked_client.post(first_url, headers=other_headers, json=payload).status_code == 404
    with Session(engine) as db:
        own_run, _ = _email(db, UUID(other["user"]["id"]), now)
        db.commit()
    assert locked_client.get(f"/api/executions/{own_run}/beta-feedback", headers=other_headers).json() is None
