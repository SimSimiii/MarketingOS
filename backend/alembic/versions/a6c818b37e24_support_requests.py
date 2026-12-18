"""Customer support requests."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a6c818b37e24"
down_revision: str | Sequence[str] | None = "a6c818b37e23"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "supportrequest",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("message", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_supportrequest_user_id", "supportrequest", ["user_id"])
    op.create_index("ix_supportrequest_status", "supportrequest", ["status"])


def downgrade() -> None:
    op.drop_index("ix_supportrequest_status", table_name="supportrequest")
    op.drop_index("ix_supportrequest_user_id", table_name="supportrequest")
    op.drop_table("supportrequest")
