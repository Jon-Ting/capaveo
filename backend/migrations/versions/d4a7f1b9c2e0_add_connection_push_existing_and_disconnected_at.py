"""add push_existing and disconnected_at to calendar_connections

Review remediation 2.4. `push_existing` records whether the user chose to copy their existing
local events to the provider on first connect (default false — a connect only imports).
`disconnected_at` marks a connection the user disconnected while keeping its imported events:
the row and its synced_events mappings survive (external ids preserved) so reconnecting the
same account re-links instead of duplicating.

Revision ID: d4a7f1b9c2e0
Revises: 0e2c93884922
Create Date: 2026-11-02 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d4a7f1b9c2e0"
down_revision: str | None = "0e2c93884922"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "calendar_connections"


def upgrade() -> None:
    op.add_column(
        _TABLE,
        sa.Column("push_existing", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(_TABLE, sa.Column("disconnected_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column(_TABLE, "disconnected_at")
    op.drop_column(_TABLE, "push_existing")
