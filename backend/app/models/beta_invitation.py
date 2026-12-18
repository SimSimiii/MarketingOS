from datetime import UTC, datetime
from uuid import UUID

from sqlmodel import Field, SQLModel


class BetaInvitation(SQLModel, table=True):
    """One named, time-limited pilot account and its single-use invitation."""

    user_id: UUID = Field(primary_key=True, foreign_key="user.id")
    token_hash: str | None = Field(default=None, unique=True, index=True)
    expires_at: datetime
    accepted_at: datetime | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
