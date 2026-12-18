"""The first operator, created from inside the VPC by a function nobody can reach
over HTTP."""

from app.core import database
from app.models.admin import AdminAuditLog, AdminUser
from app.models.beta_invitation import BetaInvitation
from app.models.user import User
from sqlmodel import Session, select

from admin.auth import verify_password
from scripts.bootstrap_admin import lambda_handler

PASSWORD = "a-long-enough-password"


def test_the_handler_creates_a_superadmin_whose_password_verifies(engine, monkeypatch):
    monkeypatch.setattr(database, "engine", engine)

    result = lambda_handler({"email": "Ops@Example.com", "password": PASSWORD})

    assert result["ok"] is True
    assert PASSWORD not in str(result)
    with Session(engine) as session:
        admin = session.exec(select(AdminUser)).one()
    assert admin.email == "ops@example.com"
    assert admin.role == "superadmin"
    assert verify_password(PASSWORD, admin.password_hash)


def test_an_existing_operator_is_refused_unless_a_reset_is_asked_for(engine, monkeypatch):
    monkeypatch.setattr(database, "engine", engine)
    lambda_handler({"email": "ops@example.com", "password": PASSWORD})

    refused = lambda_handler({"email": "ops@example.com", "password": PASSWORD + "-2"})
    reset = lambda_handler(
        {"email": "ops@example.com", "password": PASSWORD + "-2", "reset_password": True}
    )

    assert refused["ok"] is False
    assert reset["ok"] is True
    with Session(engine) as session:
        admin = session.exec(select(AdminUser)).one()
    assert verify_password(PASSWORD + "-2", admin.password_hash)


def test_a_short_password_or_a_missing_field_writes_nothing(engine, monkeypatch):
    monkeypatch.setattr(database, "engine", engine)

    assert lambda_handler({"email": "ops@example.com", "password": "short"})["ok"] is False
    assert lambda_handler({"email": "ops@example.com"})["ok"] is False
    assert lambda_handler({"email": "ops@example.com", "password": PASSWORD, "role": "god"})[
        "ok"
    ] is False
    with Session(engine) as session:
        assert session.exec(select(AdminUser)).first() is None


def test_iam_can_create_a_named_customer_invitation_without_creating_an_operator(engine, monkeypatch):
    monkeypatch.setattr(database, "engine", engine)
    result = lambda_handler({"action": "beta_invitation", "email": "pilot@example.com", "full_name": "Pilot",
                             "job_limit": 5, "expires_in_days": 7})
    assert result["ok"] is True
    assert result["invitation_path"].startswith("/invite/#")
    with Session(engine) as session:
        user = session.exec(select(User)).one()
        invitation = session.get(BetaInvitation, user.id)
        assert user.monthly_run_quota == 5 and user.status == "pending"
        assert invitation.accepted_at is None and invitation.token_hash not in str(result)
        assert session.exec(select(AdminUser)).first() is None
        assert session.exec(select(AdminAuditLog)).one().detail["channel"] == "iam_bootstrap"
