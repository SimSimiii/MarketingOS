from uuid import UUID

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel


class ProductOffer(SQLModel, table=True):
    """A product under a brand with its own existing market and knowledge scope."""

    __tablename__ = "product_offer"
    __table_args__ = (UniqueConstraint("parent_brand_id", "url", name="uq_product_offer_brand_url"),)

    id: UUID = Field(primary_key=True, foreign_key="brand.id", ondelete="CASCADE")
    parent_brand_id: UUID = Field(foreign_key="brand.id", index=True)
    name: str
    url: str
