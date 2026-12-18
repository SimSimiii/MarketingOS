from datetime import UTC, datetime, timedelta

import pytest
from sqlmodel import Session

from app.auth.beta import new_invitation_token
from app.core.config import get_settings
from app.models.beta_invitation import BetaInvitation
from app.models.enums import UserStatus
from app.models.user import User
from app.runtime.work_limits import Reservation, WorkLimitError, charge_account_job
from tests.api.test_auth import locked_client, open_signup  # noqa: F401


def test_named_invitation_activates_once_with_signup_closed_and_expires(locked_client, engine, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "allow_public_signup", False)
    token, digest = new_invitation_token()
    with Session(engine) as db:
        user = User(email="tess@example.com", full_name="Tess", password_hash="unused",
                    status=UserStatus.PENDING, monthly_run_quota=3)
        db.add(user)
        db.flush()
        owner = user.id
        db.add(BetaInvitation(user_id=owner, token_hash=digest, expires_at=datetime.now(UTC) + timedelta(days=14)))
        db.commit()
    password = "a-long-beta-password"
    assert locked_client.post("/api/auth/register", json={"email": "stranger@example.com", "password": password}).status_code == 403
    preview = locked_client.post("/api/auth/invitation", json={"token": token})
    assert preview.status_code == 200, preview.text
    assert preview.json()["email"] == "tess@example.com"
    assert preview.json()["job_limit"] == 3
    assert "token_hash" not in preview.text
    assert locked_client.post("/api/auth/invitation/accept", json={"token": token, "password": "short"}).status_code == 422
    response = locked_client.post("/api/auth/invitation/accept", json={"token": token, "password": password})
    assert response.status_code == 200, response.text
    issued = response.json()
    headers = {"Authorization": f"Bearer {issued['access_token']}"}
    assert issued["user"]["email"] == "tess@example.com"
    assert issued["user"]["beta_expires_at"]
    assert issued["user"]["beta_accepted_at"]
    assert locked_client.get("/api/auth/me", headers=headers).status_code == 200
    assert locked_client.post("/api/auth/invitation/accept", json={"token": token, "password": password}).status_code == 404
    with Session(engine) as db:
        saved = db.get(BetaInvitation, owner)
        assert saved.accepted_at and saved.token_hash is None
        saved.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.add(saved)
        db.commit()
    assert locked_client.get("/api/auth/me", headers=headers).status_code == 401
    assert locked_client.post("/api/auth/refresh", json={"refresh_token": issued["refresh_token"]}).status_code == 403
    assert locked_client.cookies.get("mos_access_token") is None
    assert locked_client.cookies.get("mos_refresh_token") is None
    assert locked_client.post("/api/auth/login", json={"email": "tess@example.com", "password": password}).status_code == 403
    with pytest.raises(WorkLimitError, match="expired"):
        Reservation(engine, owner, resume=True)


def test_beta_allowance_does_not_reset_each_month_and_saved_work_can_resume(engine):
    now = datetime.now(UTC)
    with Session(engine) as db:
        user = User(email="quota@example.com", password_hash="unused", monthly_run_quota=3, runs_used=2,
                    quota_reset_at=now - timedelta(days=45))
        db.add(user)
        db.flush()
        owner = user.id
        db.add(BetaInvitation(user_id=owner, accepted_at=now - timedelta(days=1), expires_at=now + timedelta(days=5)))
        db.commit()
    reservation = Reservation(engine, owner)
    reservation.attempt()
    reservation.finish()
    with pytest.raises(WorkLimitError, match="beta job allowance"):
        Reservation(engine, owner)
    resume = Reservation(engine, owner, resume=True)
    resume.attempt()
    resume.finish()
    with Session(engine) as db:
        user = db.get(User, owner)
        assert user.runs_used == 3
        with pytest.raises(WorkLimitError, match="beta job allowance"):
            charge_account_job(db, user, now)
        user.monthly_run_quota = 4
        charge_account_job(db, user, now)
        assert user.runs_used == 4
