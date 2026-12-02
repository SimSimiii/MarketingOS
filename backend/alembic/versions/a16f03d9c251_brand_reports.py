"""Immutable customer report snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "a16f03d9c251"
down_revision = "9cc72045ff9a"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("brandreport",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("brand_id", sa.Uuid(), sa.ForeignKey("brand.id"), nullable=False),
        sa.Column("fingerprint", sa.String(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_index("ix_brandreport_brand_id", "brandreport", ["brand_id"])
    op.create_index("ix_brandreport_fingerprint", "brandreport", ["fingerprint"], unique=True)


def downgrade():
    op.drop_table("brandreport")
