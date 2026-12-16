"""Share a versioned acquisition email for client review."""

import sqlalchemy as sa
from alembic import op
from sqlmodel.sql.sqltypes import AutoString

revision = "f9a30a2c01b5"
down_revision = "b18a2e7015bc"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "email_client_review",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("asset_id", sa.Uuid(), sa.ForeignKey("generatedasset.id", ondelete="CASCADE"), nullable=False),
        sa.Column("active_key", sa.Uuid(), unique=True),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("decision", AutoString()),
        sa.Column("feedback", AutoString(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("decided_at", sa.DateTime()),
    )
    op.create_index("ix_email_client_review_asset_id", "email_client_review", ["asset_id"])


def downgrade() -> None:
    op.drop_table("email_client_review")
