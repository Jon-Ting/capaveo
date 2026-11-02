"""clamp energy estimates and actuals to the fixed -5..+5 scale

Review remediation 5.1 (decision D2). Energy is now a fixed signed score from -5 (very
restorative) to +5 (very draining), validated in CostIn and ActualIn. Values entered before
the scale existed may fall outside it, so this migration clamps the stored energy of every
`event_costs` estimate and every `occurrence_actuals` actual to the nearest bound. The clamp
is lossy but bounded, and keeps the sign (restorative stays restorative). Money is untouched.

Energy is identified by its `resource_types.key = 'energy'`, so the migration doesn't hard-code
the lookup id. There is no downgrade of the data: once a value is clamped the original is gone,
and the old (unbounded) schema accepts the clamped value unchanged, so downgrade is a no-op.

Revision ID: e5b1c9d2f7a3
Revises: d4a7f1b9c2e0
Create Date: 2026-11-02 10:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e5b1c9d2f7a3"
down_revision: str | None = "d4a7f1b9c2e0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ENERGY_MIN = -5
_ENERGY_MAX = 5


def upgrade() -> None:
    energy_id = "(SELECT id FROM resource_types WHERE key = 'energy')"
    for table, column in (
        ("event_costs", "estimated_amount"),
        ("occurrence_actuals", "actual_amount"),
    ):
        op.execute(
            f"UPDATE {table} SET {column} = GREATEST({_ENERGY_MIN}, LEAST({_ENERGY_MAX}, {column}))"
            f" WHERE resource_type_id = {energy_id}"
            f" AND ({column} < {_ENERGY_MIN} OR {column} > {_ENERGY_MAX})"
        )


def downgrade() -> None:
    # The original out-of-range values aren't recoverable; the old schema accepts the clamped
    # values as-is, so there is nothing to undo.
    pass
