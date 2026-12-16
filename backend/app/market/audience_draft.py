from typing import Literal

from pydantic import BaseModel, Field, model_validator


class AudienceDraftSuggestion(BaseModel):
    """Editable interpretation of the user's wording, without market claims."""

    name: str = Field(max_length=120)
    organization: str = Field(max_length=400)
    workflow: str = Field(max_length=400)
    need: str = Field(max_length=400)
    trigger: str = Field(default="", max_length=400)
    clarification: str = Field(default="", max_length=240)
    clarify_field: Literal["organization", "workflow", "need", ""] = ""

    @model_validator(mode="after")
    def require_question_for_missing_detail(self):
        if self.clarify_field and not self.clarification.strip():
            raise ValueError("Provide the one question to show beside the field.")
        return self
