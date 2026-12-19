"""Distinguish a draft export from an export after review."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a6c818b37e25"
down_revision: str | Sequence[str] | None = "a6c818b37e24"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("betaexport", sa.Column("review_pending", sa.Boolean(), nullable=True))
    exports = sa.table("betaexport", sa.column("asset_id", sa.Uuid()),
                       sa.column("review_pending", sa.Boolean()))
    assets = sa.table("generatedasset", sa.column("id", sa.Uuid()), sa.column("asset_metadata", sa.JSON()))
    # A still-recovered draft was already pending when its historical export took place.
    # Other historical export states cannot be inferred from today's asset.
    op.execute(exports.update().where(exports.c.asset_id.in_(sa.select(assets.c.id).where(
        assets.c.asset_metadata["checkpoint"].as_boolean().is_(True),
        assets.c.asset_metadata["sequence_review_pending"].as_boolean().is_(True),
    ))).values(review_pending=True))


def downgrade() -> None:
    op.drop_column("betaexport", "review_pending")
