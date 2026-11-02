"""add user sustainable weekly energy

Revision ID: a7d3e9f1c0b2
Revises: f6c2a8d4b3e1
Create Date: 2026-11-03 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a7d3e9f1c0b2"
down_revision: str | None = "f6c2a8d4b3e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "users"


def upgrade() -> None:
    # Nullable: existing users keep "no target" and stay on the recent-average baseline.
    op.add_column(_TABLE, sa.Column("sustainable_weekly_energy", sa.Numeric(12, 2), nullable=True))


def downgrade() -> None:
    op.drop_column(_TABLE, "sustainable_weekly_energy")
