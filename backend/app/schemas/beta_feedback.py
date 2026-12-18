from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.types import UtcDatetime

EmailUsability = Literal["ready_to_use", "needs_changes", "would_not_use"]
PaidInterest = Literal["yes", "maybe", "no", "too_early"]


class BetaFeedbackSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: UUID
    email_version: str = Field(pattern=r"^[0-9a-f]{64}$")
    usability: EmailUsability
    improvement: str = Field(default="", max_length=600)
    paid_interest: PaidInterest

    @field_validator("improvement", mode="before")
    @classmethod
    def trim_improvement(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value


class BetaFeedbackRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    execution_id: UUID | None
    asset_id: UUID | None
    edited: bool
    usability: EmailUsability
    improvement: str
    paid_interest: PaidInterest
    submitted_at: UtcDatetime


class BetaFeedbackPrompt(BaseModel):
    asset_id: UUID
    email_version: str
    response: BetaFeedbackRead | None = None
