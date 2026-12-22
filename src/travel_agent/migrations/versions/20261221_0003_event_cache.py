"""Cache public event calendar snapshots separately from fare history."""

import sqlalchemy as sa
from alembic import op

revision = "20261221_0003"
down_revision = "20260730_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "event_cache",
        sa.Column("source", sa.String(), primary_key=True),
        sa.Column("fetched_at", sa.String(), nullable=False),
        sa.Column("listings", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("event_cache")
