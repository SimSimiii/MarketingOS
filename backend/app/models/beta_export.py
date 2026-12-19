from datetime import UTC, datetime
from uuid import UUID

from sqlmodel import Field, SQLModel


class BetaExport(SQLModel, table=True):
    """An observed download initiation or completed clipboard copy in the beta."""

    id: UUID = Field(primary_key=True)
    user_id: UUID = Field(foreign_key="betainvitation.user_id", ondelete="CASCADE", index=True)
    execution_id: UUID | None = Field(default=None, foreign_key="campaignexecution.id", ondelete="SET NULL")
    asset_id: UUID | None = Field(default=None, foreign_key="generatedasset.id", ondelete="SET NULL")
    method: str
    # Historical exports without a receipt retain an unknown review status.
    review_pending: bool | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
