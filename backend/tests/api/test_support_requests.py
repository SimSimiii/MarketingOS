from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlmodel import Session

from app.models.beta_invitation import BetaInvitation
from app.models.support_request import SupportRequest
from app.models.user import User
from tests.api.test_auth import (  # noqa: F401
    PASSWORD,
    as_account,
    locked_client,
    open_signup,
    register,
)


def test_support_requests_are_private_free_and_available_after_beta_expiry(locked_client, engine):  # noqa: F811
    account = register(locked_client, "support-test@example.com")
    owner = UUID(account["user"]["id"])
    headers = {"Authorization": f"Bearer {account['access_token']}"}
    locked_client.cookies.clear()
    now = datetime.now(UTC)
    with Session(engine) as session:
        session.add(BetaInvitation(user_id=owner, accepted_at=now, expires_at=now + timedelta(days=1)))
        user = session.get(User, owner)
        user.monthly_run_quota = user.runs_used = 1
        session.add(user)
        session.commit()

    url = "/api/auth/support-requests"
    data = {"id": str(uuid4()), "category": "problem", "message": "Analysis is paused."}
    assert locked_client.post(url, json=data).status_code == 401
    response = locked_client.post(url, json=data, headers=headers)
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "open"
    assert locked_client.post(url, json=data, headers=headers).json() == response.json()
    assert len(locked_client.get(url, headers=headers).json()) == 1
    other = as_account(locked_client, "other-support@example.com")
    assert locked_client.get(url, headers=other).json() == []
    assert locked_client.post(url, json=data, headers=other).status_code == 409

    with Session(engine) as session:
        invitation = session.get(BetaInvitation, owner)
        invitation.expires_at = now - timedelta(seconds=1)
        session.add(invitation)
        session.commit()
    assert locked_client.get(url, headers=headers).status_code == 401
    assert locked_client.get("/api/brands", headers=headers).status_code == 401
    deletion = {"id": str(uuid4()), "category": "deletion", "message": "Remove my workspace and account.",
                "email": "support-test@example.com", "password": "wrong"}
    assert locked_client.post(f"{url}/verified", json=deletion).status_code == 401
    deletion["password"] = PASSWORD
    accepted = locked_client.post(f"{url}/verified", json=deletion)
    assert accepted.status_code == 201, accepted.text
    assert "password" not in accepted.json() and "access_token" not in accepted.json()
    assert "set-cookie" not in accepted.headers
    assert locked_client.get("/api/brands", headers=headers).status_code == 401
    with Session(engine) as session:
        assert session.get(User, owner).runs_used == 1
        row = session.get(SupportRequest, UUID(deletion["id"]))
        assert row.user_id == owner and row.category == "deletion"
