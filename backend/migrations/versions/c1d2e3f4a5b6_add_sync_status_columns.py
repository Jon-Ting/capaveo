"""add sync status columns to calendar_connections

Revision ID: c1d2e3f4a5b6
Revises: 85756a54900c
Create Date: 2026-09-28 22:40:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c1d2e3f4a5b6"
down_revision: str | None = "85756a54900c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "calendar_connections"


def upgrade() -> None:
    op.add_column(_TABLE, sa.Column("last_sync_status", sa.String(length=32), nullable=True))
    op.add_column(_TABLE, sa.Column("last_sync_error", sa.String(length=255), nullable=True))
    op.add_column(_TABLE, sa.Column("last_error_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column(_TABLE, "last_error_at")
    op.drop_column(_TABLE, "last_sync_error")
    op.drop_column(_TABLE, "last_sync_status")
