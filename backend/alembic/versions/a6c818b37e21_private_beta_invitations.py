"""Private beta invitation and access expiry."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a6c818b37e21"
down_revision: str | Sequence[str] | None = "f9a30a2c01b5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "betainvitation",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("accepted_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_index("ix_betainvitation_token_hash", "betainvitation", ["token_hash"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_betainvitation_token_hash", table_name="betainvitation")
    op.drop_table("betainvitation")
