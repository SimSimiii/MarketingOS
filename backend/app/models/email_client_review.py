from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


class EmailClientReview(SQLModel, table=True):
    """A client's decision applies to the immutable email they were shown."""

    __tablename__ = "email_client_review"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    asset_id: UUID = Field(foreign_key="generatedasset.id", ondelete="CASCADE", index=True)
    # Equal to asset_id while the link is usable. A unique constraint serializes creation.
    active_key: UUID | None = Field(default=None, unique=True)
    snapshot: dict = Field(sa_column=Column(JSON, nullable=False))
    decision: str | None = None
    feedback: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    decided_at: datetime | None = None
