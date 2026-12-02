"""An export is a dated view of stored findings, never a new analysis."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.types import UtcDatetime

ReportSectionKey = Literal["business", "offer", "evidence", "audiences", "research", "arguments", "competitors"]


class ReportOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    detail: Literal["summary", "full"] = "summary"
    audience: str | None = Field(default=None, min_length=1, max_length=300)
    sections: list[ReportSectionKey] | None = Field(default=None, min_length=1, max_length=7)

    @model_validator(mode="after")
    def unique_sections(self):
        if self.sections is not None and len(set(self.sections)) != len(self.sections):
            raise ValueError("Choose each section only once.")
        return self


class ReportCitation(BaseModel):
    label: str
    url: str = ""
    quote: str = ""


class ReportItem(BaseModel):
    title: str = ""
    text: str
    status: str = ""
    sources: list[ReportCitation] = Field(default_factory=list)


class ReportSection(BaseModel):
    key: ReportSectionKey
    title: str
    basis: str
    items: list[ReportItem]
    notes: list[str] = Field(default_factory=list)


class ReportData(BaseModel):
    template_version: int = 1
    brand_name: str
    website: str = ""
    generated_at: datetime
    options: ReportOptions
    source_versions: dict[str, str] = Field(default_factory=dict)
    sections: list[ReportSection]


class ReportSectionAvailability(BaseModel):
    key: ReportSectionKey
    title: str
    available: bool
    reason: str = ""


class ReportAvailability(BaseModel):
    sections: list[ReportSectionAvailability]
    audiences: list[str]
    default_audience: str | None = None


class BrandReportRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    brand_id: UUID
    brand_name: str
    created_at: UtcDatetime
    options: ReportOptions
    section_titles: list[str]
