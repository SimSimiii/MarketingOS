from uuid import UUID

import pytest
from sqlmodel import Session

from app.auth.tokens import create_access_token
from app.core.config import get_settings
from app.models.agent_execution import AgentExecution
from app.models.campaign import Campaign
from app.models.campaign_execution import CampaignExecution
from app.models.enums import AssetType, ExecutionStatus
from app.models.generated_asset import GeneratedAsset
from app.models.user import User


@pytest.fixture
def shared_email(engine, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_required", True)
    with Session(engine) as session:
        owner = User(email="owner@example.test", password_hash="fixture")
        other = User(email="other@example.test", password_hash="fixture")
        session.add_all((owner, other))
        session.flush()
        campaign = Campaign(owner_id=owner.id, name="Client launch", request="Write an acquisition email.")
        session.add(campaign)
        session.flush()
        execution = CampaignExecution(
            campaign_id=campaign.id, status=ExecutionStatus.COMPLETED,
            result={"intelligence": {"selected_audience": "Busy parents"}, "internal": "workspace notes"},
        )
        session.add(execution)
        session.flush()
        agent = AgentExecution(
            campaign_execution_id=execution.id, agent_id="writer", agent_name="Writer", sequence_order=1,
        )
        session.add(agent)
        session.flush()
        asset = GeneratedAsset(
            campaign_execution_id=execution.id, agent_execution_id=agent.id, asset_type=AssetType.EMAIL,
            title="A clean seat by morning", content="Subject: A clean seat by morning\n\nWe clean by hand.",
            content_html="<p>We clean by hand.</p>",
            asset_metadata={"selected_brief": {"acquisition_argument": {
                "argument": "Hand cleaning for every seat model",
                "buyer_reason": "Avoid guessing which cleaner to use",
                "proof": [{
                    "quote": "Manufacturer instructions are followed.", "source": "https://example.test/faq",
                    "conditions": ["For supported models"], "evidence_id": "E1",
                }],
            }}},
        )
        session.add(asset)
        session.flush()
        endpoint = f"/api/executions/{execution.id}/assets/{asset.id}/client-review"
        asset_id = asset.id

        def authorization(user):
            token, _ = create_access_token(user.id, user.email, user.role.value, user.plan.value)
            return {"Authorization": f"Bearer {token}"}

        owners = authorization(owner), authorization(other)
        session.commit()
        return endpoint, asset_id, *owners


def _publish(client, endpoint, owner):
    created = client.post(endpoint, headers=owner)
    assert created.status_code == 200, created.text
    return {"Authorization": f"Bearer {created.json()['token']}"}


def test_link_is_scoped_and_approval_is_retrievable_without_an_account(client, shared_email):
    endpoint, _, owner, other = shared_email
    assert client.get(endpoint, headers=owner).json() is None
    for method in ("GET", "POST", "DELETE"):
        assert client.request(method, endpoint, headers=other).status_code == 404
    assert client.get("/api/client-review").status_code == 404
    assert client.get("/api/client-review", headers=owner).status_code == 404
    guest = _publish(client, endpoint, owner)
    assert _publish(client, endpoint, owner) == guest
    assert client.get(endpoint, headers=guest).status_code == 401
    read = client.get("/api/client-review", headers=guest)
    assert read.headers["cache-control"] == "no-store"
    assert read.json()["email"] == {
        "title": "A clean seat by morning", "content": "Subject: A clean seat by morning\n\nWe clean by hand.",
        "content_html": "<p>We clean by hand.</p>", "audience": "Busy parents",
        "argument": "Hand cleaning for every seat model", "buyer_reason": "Avoid guessing which cleaner to use",
        "proof": [{
            "quote": "Manufacturer instructions are followed.", "source": "https://example.test/faq",
            "conditions": ["For supported models"],
        }],
    }
    approved = client.post("/api/client-review", headers=guest, json={"decision": "approved"})
    assert approved.status_code == 200, approved.text
    assert client.post("/api/client-review", headers=guest, json={"decision": "approved"}).json() == approved.json()
    assert client.get(endpoint, headers=owner).json()["decision"] == "approved"
    assert client.post("/api/client-review", headers=guest, json={
        "decision": "changes_requested", "feedback": "Shorten the opening.",
    }).status_code == 409


def test_targeted_feedback_new_version_and_revocation(client, engine, shared_email):
    endpoint, asset_id, owner, _ = shared_email
    guest = _publish(client, endpoint, owner)
    data = {"decision": "changes_requested", "feedback": "   "}
    assert client.post("/api/client-review", headers=guest, json=data).status_code == 422
    data["feedback"] = " Shorten the opening. "
    response = client.post("/api/client-review", headers=guest, json=data)
    assert response.status_code == 200, response.text
    assert client.get(endpoint, headers=owner).json()["feedback"] == "Shorten the opening."
    with Session(engine) as session:
        asset = session.get(GeneratedAsset, UUID(str(asset_id)))
        assert asset.content.endswith("We clean by hand.")
        asset.content = "Subject: A clean seat by morning\n\nYour updated opening."
        session.add(asset)
        session.commit()
    stale = client.get(endpoint, headers=owner).json()
    assert stale["outdated"] and stale["token"] is None
    assert client.get("/api/client-review", headers=guest).status_code == 410
    assert client.post("/api/client-review", headers=guest, json={"decision": "approved"}).status_code == 410
    replacement = _publish(client, endpoint, owner)
    assert replacement != guest
    assert client.get("/api/client-review", headers=guest).status_code == 404
    assert client.get("/api/client-review", headers=replacement).json()["decision"] is None
    assert client.delete(endpoint, headers=owner).status_code == 204
    assert client.get("/api/client-review", headers=replacement).status_code == 404
