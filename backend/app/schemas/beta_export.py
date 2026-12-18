from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

BetaExportMethod = Literal["download_text", "download_html", "copy_text", "copy_html", "copy_body"]


class BetaExportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    asset_id: UUID | None = None
    method: BetaExportMethod
