from uuid import UUID

from sqlmodel import Field, SQLModel


class BrandCampaignPreferences(SQLModel, table=True):
    __tablename__ = "brand_campaign_preferences"

    brand_id: UUID = Field(primary_key=True, foreign_key="brand.id", ondelete="CASCADE")
    sender_name: str = ""
    directions: str = ""
