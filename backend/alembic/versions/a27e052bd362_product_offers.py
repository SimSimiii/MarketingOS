"""Add product offers beneath brands.

Revision ID: a27e052bd362
Revises: a16f03d9c251
"""

import sqlalchemy as sa
from alembic import op

revision = "a27e052bd362"
down_revision = "a16f03d9c251"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "product_offer",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("parent_brand_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("url", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["id"], ["brand.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parent_brand_id"], ["brand.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("parent_brand_id", "url", name="uq_product_offer_brand_url"),
    )
    op.create_index("ix_product_offer_parent_brand_id", "product_offer", ["parent_brand_id"])


def downgrade() -> None:
    op.drop_index("ix_product_offer_parent_brand_id", table_name="product_offer")
    op.drop_table("product_offer")
