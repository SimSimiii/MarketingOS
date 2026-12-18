"""Voluntary first-email feedback for private beta accounts."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a6c818b37e22"
down_revision: str | Sequence[str] | None = "a6c818b37e21"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "betafeedback",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=True),
        sa.Column("asset_id", sa.Uuid(), nullable=True),
        sa.Column("email_version", sa.String(), nullable=False),
        sa.Column("edited", sa.Boolean(), nullable=False),
        sa.Column("usability", sa.String(), nullable=False),
        sa.Column("improvement", sa.String(), nullable=False),
        sa.Column("paid_interest", sa.String(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["betainvitation.user_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["execution_id"], ["campaignexecution.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["asset_id"], ["generatedasset.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("user_id"),
    )


def downgrade() -> None:
    op.drop_table("betafeedback")
