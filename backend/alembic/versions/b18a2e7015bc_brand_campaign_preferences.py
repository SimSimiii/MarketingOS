"""Save campaign defaults shared by a brand's product workspaces."""

import sqlalchemy as sa
from alembic import op
from sqlmodel.sql.sqltypes import AutoString

revision = "b18a2e7015bc"
down_revision = "a27e052bd362"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "brand_campaign_preferences",
        sa.Column("brand_id", sa.Uuid(), nullable=False),
        sa.Column("sender_name", AutoString(), nullable=False),
        sa.Column("directions", AutoString(), nullable=False),
        sa.ForeignKeyConstraint(["brand_id"], ["brand.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("brand_id"),
    )


def downgrade() -> None:
    op.drop_table("brand_campaign_preferences")
