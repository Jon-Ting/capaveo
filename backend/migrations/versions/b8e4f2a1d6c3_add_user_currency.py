"""add user currency

Revision ID: b8e4f2a1d6c3
Revises: a7d3e9f1c0b2
Create Date: 2026-11-04 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b8e4f2a1d6c3"
down_revision: str | None = "a7d3e9f1c0b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "users"


def upgrade() -> None:
    # ISO 4217 code for money display. Default USD so existing users are unchanged.
    op.add_column(
        _TABLE,
        sa.Column("currency", sa.String(3), nullable=False, server_default="USD"),
    )


def downgrade() -> None:
    op.drop_column(_TABLE, "currency")
