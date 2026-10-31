"""add user timezone

Revision ID: 95688d2362b1
Revises: c1d2e3f4a5b6
Create Date: 2026-10-31 13:12:12.636208

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "95688d2362b1"
down_revision: str | None = "c1d2e3f4a5b6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "users"


def upgrade() -> None:
    op.add_column(
        _TABLE,
        sa.Column("timezone", sa.String(length=64), server_default="UTC", nullable=False),
    )
    op.add_column(
        _TABLE,
        sa.Column("tz_backfill_pending", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    # Existing users created their events before zones were stored. Their first non-UTC
    # zone choice re-anchors those events (app/services/users.py), then clears the flag.
    op.execute("UPDATE users SET tz_backfill_pending = true")


def downgrade() -> None:
    # Re-anchored events keep their zones; only the user columns go.
    op.drop_column(_TABLE, "tz_backfill_pending")
    op.drop_column(_TABLE, "timezone")
