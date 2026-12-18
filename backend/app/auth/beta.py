"""Private beta admission and one-time invitation credentials."""

import hashlib
import secrets
from datetime import UTC, datetime

from sqlmodel import Session, col, select

from app.models.beta_invitation import BetaInvitation
from app.models.enums import UserStatus
from app.models.user import User


def invitation_digest(token: str) -> str:
    # Opaque 384-bit tokens can be stored as digests without sharing the
    # platform signing secret or password pepper with the administration API.
    return hashlib.sha256(f"marketingos:beta:{token}".encode()).hexdigest()


def new_invitation_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(48)
    return token, invitation_digest(token)


def access_error(invitation: BetaInvitation | None, now: datetime | None = None) -> str | None:
    if invitation is None:
        return None
    if invitation.expires_at.replace(tzinfo=UTC) <= (now or datetime.now(UTC)):
        return "Your private beta access has expired. Contact the person who invited you."
    if invitation.accepted_at is None:
        return "Accept your private beta invitation before signing in."
    return None


class InvitationError(Exception):
    def __init__(self, message: str, status_code: int = 404) -> None:
        super().__init__(message)
        self.status_code = status_code


def pending_invitation(session: Session, token: str) -> tuple[BetaInvitation, User]:
    row = session.exec(select(BetaInvitation).where(col(BetaInvitation.token_hash) == invitation_digest(token))).first()
    user = session.get(User, row.user_id) if row is not None else None
    if row is None or row.accepted_at is not None or user is None or user.status != UserStatus.PENDING:
        raise InvitationError("This invitation is unavailable or has already been accepted.")
    if row.expires_at.replace(tzinfo=UTC) <= datetime.now(UTC):
        raise InvitationError("This invitation has expired. Ask the sender for a new one.", 410)
    return row, user


def accept_invitation(session: Session, token: str, password: str) -> User:
    from sqlalchemy import update

    from app.auth.passwords import hash_password

    _, user = pending_invitation(session, token)
    password_hash = hash_password(password)
    now = datetime.now(UTC)
    # Match the back-office's user-then-invitation locking order on Postgres.
    user = session.exec(select(User).where(User.id == user.id).with_for_update()).first()
    if user is None or user.status != UserStatus.PENDING:
        raise InvitationError("This invitation is unavailable or has already been accepted.")
    claimed = session.execute(update(BetaInvitation).where(
        BetaInvitation.user_id == user.id,
        BetaInvitation.token_hash == invitation_digest(token),
        col(BetaInvitation.accepted_at).is_(None), BetaInvitation.expires_at > now,
    ).values(token_hash=None, accepted_at=now).execution_options(synchronize_session=False))
    activated = session.execute(update(User).where(
        User.id == user.id, User.status == UserStatus.PENDING,
    ).values(password_hash=password_hash, status=UserStatus.ACTIVE, updated_at=now).execution_options(synchronize_session=False))
    if claimed.rowcount != 1 or activated.rowcount != 1:
        session.rollback()
        raise InvitationError("This invitation has changed. Open the latest invitation or sign in.", 409)
    session.expire_all()
    session.refresh(user)
    return user
