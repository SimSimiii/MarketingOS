from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.schemas.auth import LoginRequest
from app.schemas.types import UtcDatetime

SupportCategory = Literal["problem", "access", "data", "deletion", "question"]
SupportStatus = Literal["open", "resolved"]


class SupportRequestCreate(BaseModel):
    id: UUID
    category: SupportCategory
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class VerifiedSupportRequestCreate(SupportRequestCreate, LoginRequest):
    pass


class SupportRequestRead(SupportRequestCreate):
    model_config = ConfigDict(from_attributes=True)

    status: SupportStatus
    created_at: UtcDatetime
    resolved_at: UtcDatetime | None
