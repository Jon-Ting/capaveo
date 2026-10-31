"""add occurrence actuals

Move logged actuals from `event_costs.actual_amount` (one value per event, which the old
aggregation copied onto every occurrence of a series) to `occurrence_actuals` (one value per
occurrence). Each existing actual becomes one row:

- a one-off event's goes on its start, its only occurrence;
- a series' goes on its latest live occurrence that started at or before the event's
  `updated_at` (the event was last saved no earlier than when the actual was logged), else on
  its first live occurrence, else (rule unparseable or every occurrence cancelled) on its start.

The expansion below mirrors app/services/recurrence.py at this revision: the rule is expanded
in the event's zone, and EXDATEs are UTC instants. It is inlined so that later app changes
can't alter what this migration does.

Downgrade puts back, per event and resource, the actual of the latest occurrence. Other
occurrences' actuals are lost then, because the old schema holds one value per series.

Revision ID: 0e2c93884922
Revises: 95688d2362b1
Create Date: 2026-10-31 20:04:49.222555

"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo, available_timezones

import sqlalchemy as sa
from alembic import op
from dateutil.rrule import rrulestr

# revision identifiers, used by Alembic.
revision: str = "0e2c93884922"
down_revision: str | None = "95688d2362b1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "occurrence_actuals"


def upgrade() -> None:
    op.create_table(
        _TABLE,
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

    logged = op.get_bind().execute(
        sa.text(
            "SELECT c.event_id, c.resource_type_id, c.actual_amount,"
            " e.start_at, e.rrule, e.exdates, e.tz, e.updated_at"
            " FROM event_costs AS c JOIN events AS e ON e.id = c.event_id"
            " WHERE c.actual_amount IS NOT NULL"
        )
    )
    zones = available_timezones() - {"localtime"}
    moved: dict[tuple[uuid.UUID, datetime, int], Decimal] = {}
    for row in logged:
        start = row.start_at
        if row.rrule:
            start = _series_occurrence(row, zones)
        key = (row.event_id, start, row.resource_type_id)
        # Two cost rows for one resource (never written by the app) were both counted; sum them.
        moved[key] = moved.get(key, Decimal("0")) + row.actual_amount

    if moved:
        actuals = sa.table(
            _TABLE,
            sa.column("id", sa.Uuid()),
            sa.column("event_id", sa.Uuid()),
            sa.column("occurrence_start", sa.DateTime(timezone=True)),
            sa.column("resource_type_id", sa.Integer()),
            sa.column("actual_amount", sa.Numeric(precision=12, scale=2)),
        )
        op.bulk_insert(
            actuals,
            [
                {
                    "id": uuid.uuid4(),
                    "event_id": event_id,
                    "occurrence_start": start,
                    "resource_type_id": resource_type_id,
                    "actual_amount": amount,
                }
                for (event_id, start, resource_type_id), amount in moved.items()
            ],
        )
    op.drop_column("event_costs", "actual_amount")


def downgrade() -> None:
    op.add_column(
        "event_costs",
        sa.Column("actual_amount", sa.Numeric(precision=12, scale=2), nullable=True),
    )
    # An actual needs a cost row to live on; one logged without an estimate gets a 0 estimate.
    op.execute(
        """
        INSERT INTO event_costs (id, event_id, resource_type_id, estimated_amount)
        SELECT gen_random_uuid(), a.event_id, a.resource_type_id, 0
        FROM (SELECT DISTINCT event_id, resource_type_id FROM occurrence_actuals) AS a
        WHERE NOT EXISTS (
            SELECT 1 FROM event_costs AS c
            WHERE c.event_id = a.event_id AND c.resource_type_id = a.resource_type_id
        )
        """
    )
    op.execute(
        """
        UPDATE event_costs AS c SET actual_amount = latest.actual_amount
        FROM (
            SELECT DISTINCT ON (event_id, resource_type_id)
                event_id, resource_type_id, actual_amount
            FROM occurrence_actuals
            ORDER BY event_id, resource_type_id, occurrence_start DESC
        ) AS latest
        WHERE c.event_id = latest.event_id AND c.resource_type_id = latest.resource_type_id
        """
    )
    op.drop_table(_TABLE)


def _series_occurrence(row: sa.Row, zones: set[str]) -> datetime:
    """Return the occurrence that takes a series' event-wide actual (see the docstring)."""
    zone = ZoneInfo(row.tz if row.tz in zones else "UTC")
    try:
        rule = rrulestr(row.rrule, dtstart=row.start_at.astimezone(zone))
    except (ValueError, TypeError):
        return row.start_at
    cancelled = _cancelled(row.exdates)
    latest: datetime | None = None
    for occurrence in rule:
        occurrence = occurrence.astimezone(UTC)
        if occurrence in cancelled:
            continue
        if occurrence > row.updated_at:
            return latest or occurrence
        latest = occurrence
    return latest or row.start_at


def _cancelled(exdates: str | None) -> set[datetime]:
    """Parse the comma-separated EXDATE instants (naive ones are UTC); skip unreadable ones."""
    result: set[datetime] = set()
    for raw in (exdates or "").split(","):
        try:
            parsed = datetime.fromisoformat(raw.strip())
        except ValueError:
            continue
        result.add(parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC))
    return result
