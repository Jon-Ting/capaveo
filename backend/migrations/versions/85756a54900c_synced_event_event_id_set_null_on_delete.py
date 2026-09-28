"""synced_event event_id set null on delete

Revision ID: 85756a54900c
Revises: 22ba93f1c134
Create Date: 2026-09-28 20:33:00.480194

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "85756a54900c"
down_revision: str | None = "22ba93f1c134"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_FK = "synced_events_event_id_fkey"


def upgrade() -> None:
    op.alter_column("synced_events", "event_id", existing_type=sa.Uuid(), nullable=True)
    op.drop_constraint(_FK, "synced_events", type_="foreignkey")
    op.create_foreign_key(_FK, "synced_events", "events", ["event_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    op.drop_constraint(_FK, "synced_events", type_="foreignkey")
    op.create_foreign_key(_FK, "synced_events", "events", ["event_id"], ["id"], ondelete="CASCADE")
    op.alter_column("synced_events", "event_id", existing_type=sa.Uuid(), nullable=False)
