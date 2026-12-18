"""review-remediation schema changes (squashed)

Collapses the per-task migrations added across the review-remediation work into one, since
there is no deployed database whose history needs preserving. On top of the pre-remediation
head (c1d2e3f4a5b6) it applies the net schema:

- users: timezone + tz_backfill_pending (1.1), sustainable_weekly_energy (5.4), currency (6.4)
- occurrence_actuals table, and drop event_costs.actual_amount (1.4)
- calendar_connections: push_existing + disconnected_at (2.4)
- tags: default_energy + default_money (5.2)

The original per-task migrations also ran one-off data steps (tz backfill flag, energy clamp
to the -5..+5 scale, moving actuals out of event_costs). Those only ever touched pre-existing
rows; on a fresh database there are none, so this squash is DDL only. New columns keep the same
defaults the models use, so new rows are identical to what the chain produced.

Revision ID: f0a1b2c3d4e5
Revises: c1d2e3f4a5b6
Create Date: 2026-11-05 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f0a1b2c3d4e5"
down_revision: str | None = "c1d2e3f4a5b6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # users: per-user settings.
    op.add_column(
        "users",
        sa.Column("timezone", sa.String(length=64), server_default="UTC", nullable=False),
    )
    op.add_column(
        "users",
        sa.Column("tz_backfill_pending", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(
        "users",
        sa.Column("sustainable_weekly_energy", sa.Numeric(precision=12, scale=2), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("currency", sa.String(length=3), server_default="USD", nullable=False),
    )

    # calendar_connections: opt-in outbound copy + kept-link disconnect.
    op.add_column(
        "calendar_connections",
        sa.Column("push_existing", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(
        "calendar_connections",
        sa.Column("disconnected_at", sa.DateTime(timezone=True), nullable=True),
    )

    # tags: per-tag default costs.
    op.add_column(
        "tags", sa.Column("default_energy", sa.Numeric(precision=12, scale=2), nullable=True)
    )
    op.add_column(
        "tags", sa.Column("default_money", sa.Numeric(precision=12, scale=2), nullable=True)
    )

    # occurrence_actuals: actuals move from one value per event to one per occurrence.
    op.create_table(
        "occurrence_actuals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("occurrence_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resource_type_id", sa.Integer(), nullable=False),
        sa.Column("actual_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.ForeignKeyConstraint(["event_id"], ["events.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["resource_type_id"], ["resource_types.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "event_id",
            "occurrence_start",
            "resource_type_id",
            name="uq_occurrence_actual",
            deferrable=True,
            initially="DEFERRED",
        ),
    )
    op.drop_column("event_costs", "actual_amount")


def downgrade() -> None:
    op.add_column(
        "event_costs",
        sa.Column("actual_amount", sa.Numeric(precision=12, scale=2), nullable=True),
    )
    op.drop_table("occurrence_actuals")

    op.drop_column("tags", "default_money")
    op.drop_column("tags", "default_energy")

    op.drop_column("calendar_connections", "disconnected_at")
    op.drop_column("calendar_connections", "push_existing")

    op.drop_column("users", "currency")
    op.drop_column("users", "sustainable_weekly_energy")
    op.drop_column("users", "tz_backfill_pending")
    op.drop_column("users", "timezone")
