from datetime import UTC, datetime
from uuid import UUID

from sqlmodel import Field, SQLModel


class BetaFeedback(SQLModel, table=True):
    """One voluntary first-email response per beta participant."""

    user_id: UUID = Field(primary_key=True, foreign_key="betainvitation.user_id", ondelete="CASCADE")
    execution_id: UUID | None = Field(default=None, foreign_key="campaignexecution.id", ondelete="SET NULL")
    asset_id: UUID | None = Field(default=None, foreign_key="generatedasset.id", ondelete="SET NULL")
    email_version: str
    edited: bool = False
    usability: str
    improvement: str = ""
    paid_interest: str
    submitted_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
