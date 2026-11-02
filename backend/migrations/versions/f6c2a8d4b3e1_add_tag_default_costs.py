"""add tag default costs

Revision ID: f6c2a8d4b3e1
Revises: e5b1c9d2f7a3
Create Date: 2026-11-02 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f6c2a8d4b3e1"
down_revision: str | None = "e5b1c9d2f7a3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "tags"


def upgrade() -> None:
    # Nullable, so existing tags keep "no default" and aren't affected.
    op.add_column(_TABLE, sa.Column("default_energy", sa.Numeric(12, 2), nullable=True))
    op.add_column(_TABLE, sa.Column("default_money", sa.Numeric(12, 2), nullable=True))


def downgrade() -> None:
    op.drop_column(_TABLE, "default_money")
    op.drop_column(_TABLE, "default_energy")
