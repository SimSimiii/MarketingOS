from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

Decision = Literal["approved", "changes_requested"]


class ClientReviewProof(BaseModel):
    quote: str
    source: str
    conditions: list[str]


class ClientReviewSnapshot(BaseModel):
    title: str
    content: str
    content_html: str | None
    audience: str
    argument: str
    buyer_reason: str
    proof: list[ClientReviewProof]


class ClientReviewResponse(BaseModel):
    decision: Decision | None
    feedback: str
    decided_at: datetime | None


class ClientReviewRead(ClientReviewResponse):
    email: ClientReviewSnapshot


class ClientReviewLink(ClientReviewResponse):
    token: str | None
    active: bool
    outdated: bool


class ClientReviewSubmit(BaseModel):
    decision: Decision
    feedback: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def check_feedback(self) -> Self:
        self.feedback = self.feedback.strip()
        if self.decision == "changes_requested" and not self.feedback:
            raise ValueError("Describe what should change.")
        if self.decision == "approved" and self.feedback:
            raise ValueError("Use a change request to send feedback.")
        return self
