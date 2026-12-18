"""Observed beta email export actions."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a6c818b37e23"
down_revision: str | Sequence[str] | None = "a6c818b37e22"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "betaexport",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=True),
        sa.Column("asset_id", sa.Uuid(), nullable=True),
        sa.Column("method", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["betainvitation.user_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["execution_id"], ["campaignexecution.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["asset_id"], ["generatedasset.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_betaexport_user_id", "betaexport", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_betaexport_user_id", table_name="betaexport")
    op.drop_table("betaexport")
