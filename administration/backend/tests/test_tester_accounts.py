"""Operators create the accounts testers sign in with; public signup stays shut."""

from __future__ import annotations

import pytest
from app.auth import service as platform_auth
from app.core.config import get_settings
from app.models.admin import AdminAuditLog
from app.models.enums import AdminRole
from sqlmodel import select

from admin.config import get_admin_settings


@pytest.fixture
def platform_pepper(monkeypatch):
    """The console holding the same pepper the platform verifies with."""
    monkeypatch.setattr(
        get_admin_settings(), "platform_password_pepper", get_settings().password_pepper
    )


def test_a_generated_password_is_shown_once_and_signs_in_on_the_platform(
    client, session, sign_in, platform_pepper
):
    response = client.post(
        "/api/users",
        json={"email": "Tester@Example.com", "full_name": "Tess", "plan": "pro"},
        headers=sign_in(AdminRole.ADMIN),
    )

    assert response.status_code == 201, response.text
    body = response.json()
    password = body["generated_password"]
    assert password and len(password) >= 10
    assert body["user"]["email"] == "tester@example.com"
    assert body["user"]["plan"] == "pro"
    user = platform_auth.authenticate(session, email="tester@example.com", password=password)
    assert user.full_name == "Tess"


def test_a_chosen_password_is_used_and_never_echoed(client, session, sign_in, platform_pepper):
    response = client.post(
        "/api/users",
        json={"email": "chosen@example.com", "password": "a-chosen-password"},
        headers=sign_in(AdminRole.ADMIN),
    )

    assert response.status_code == 201
    assert response.json()["generated_password"] is None
    assert "a-chosen-password" not in response.text
    platform_auth.authenticate(session, email="chosen@example.com", password="a-chosen-password")


def test_the_creation_is_audited_without_the_password(client, session, sign_in, platform_pepper):
    client.post(
        "/api/users",
        json={"email": "audited@example.com", "password": "a-chosen-password"},
        headers=sign_in(AdminRole.ADMIN),
    )

    row = session.exec(select(AdminAuditLog).where(AdminAuditLog.action == "user.create")).one()
    assert row.detail["email"] == "audited@example.com"
    assert "a-chosen-password" not in str(row.detail)


def test_support_cannot_create_and_an_address_cannot_be_taken_twice(
    client, sign_in, platform_pepper
):
    body = {"email": "twice@example.com", "password": "a-chosen-password"}

    assert client.post("/api/users", json=body, headers=sign_in(AdminRole.SUPPORT)).status_code == 403
    admin = sign_in(AdminRole.ADMIN)
    assert client.post("/api/users", json=body, headers=admin).status_code == 201
    assert client.post("/api/users", json=body, headers=admin).status_code == 409


def test_without_the_platform_pepper_the_feature_is_off_rather_than_wrong(
    client, sign_in, monkeypatch
):
    """A hash made with the wrong pepper is an account nobody can sign in to."""
    monkeypatch.setattr(get_admin_settings(), "platform_password_pepper", "")
    response = client.post(
        "/api/users",
        json={"email": "nopepper@example.com", "password": "a-chosen-password"},
        headers=sign_in(AdminRole.ADMIN),
    )

    assert response.status_code == 503


def test_named_beta_invitation_is_admin_only_and_can_be_reissued_before_acceptance(client, session, sign_in):
    from app.auth.beta import InvitationError, accept_invitation, pending_invitation

    body = {"email": "Beta@Example.com", "full_name": "Beta Tester", "job_limit": 6, "expires_in_days": 14}
    endpoint = "/api/users/beta-invitations"
    assert client.post(endpoint, json=body, headers=sign_in(AdminRole.SUPPORT)).status_code == 403
    admin = sign_in(AdminRole.ADMIN)
    first = client.post(endpoint, json=body, headers=admin)
    assert first.status_code == 201, first.text
    receipt = first.json()
    assert receipt["user"]["status"] == "pending"
    assert receipt["user"]["monthly_run_quota"] == 6
    token = receipt["invitation_path"].split("#")[1]
    assert pending_invitation(session, token)[1].email == "beta@example.com"
    renewed = client.post(endpoint, json=body, headers=admin).json()
    new_token = renewed["invitation_path"].split("#")[1]
    session.expire_all()
    with pytest.raises(InvitationError):
        pending_invitation(session, token)
    user = accept_invitation(session, new_token, "a-long-password")
    session.commit()
    assert client.post(endpoint, json=body, headers=admin).status_code == 409
    extended = client.post(f"/api/users/{user.id}/beta-access/extend", json={"expires_in_days": 7}, headers=admin)
    assert extended.status_code == 200, extended.text
    assert extended.json()["beta_expires_at"] > renewed["user"]["beta_expires_at"]
    logs = session.exec(select(AdminAuditLog)).all()
    assert token not in str([row.detail for row in logs]) and new_token not in str([row.detail for row in logs])


def test_back_office_reads_the_beta_response_without_email_content(client, session, sign_in):
    from datetime import UTC, datetime, timedelta

    from app.models.beta_feedback import BetaFeedback
    from app.models.beta_invitation import BetaInvitation
    from app.models.user import User

    now = datetime.now(UTC)
    user = User(email="pilot-feedback@example.com", password_hash="unused", monthly_run_quota=8)
    session.add(user)
    session.flush()
    session.add(BetaInvitation(user_id=user.id, accepted_at=now - timedelta(days=1), expires_at=now + timedelta(days=7)))
    session.flush()
    session.add(BetaFeedback(user_id=user.id, email_version="a" * 64, edited=True,
                             usability="needs_changes", paid_interest="maybe", improvement="Make the offer clearer."))
    session.commit()
    result = client.get(f"/api/users/{user.id}", headers=sign_in(AdminRole.SUPPORT))
    assert result.status_code == 200, result.text
    feedback = result.json()["beta_feedback"]
    assert feedback["improvement"] == "Make the offer clearer."
    assert feedback["paid_interest"] == "maybe" and feedback["edited"] is True
    assert "email_version" not in feedback and "content" not in feedback
