"""Estimated-vs-actual variance in aggregation (absent-not-zero semantics)."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from app.schemas.event import CostOut, OccurrenceOut, TagRef
from app.services.aggregation import aggregate


def _occ(start, hours, energy_est, energy_act=None, money_est=0, money_act=None, tags=()):
    costs = [
        CostOut(
            resource_key="energy",
            estimated_amount=Decimal(str(energy_est)),
            actual_amount=None if energy_act is None else Decimal(str(energy_act)),
        ),
        CostOut(
            resource_key="money",
            estimated_amount=Decimal(str(money_est)),
            actual_amount=None if money_act is None else Decimal(str(money_act)),
        ),
    ]
    tag_refs = [TagRef(id=uuid.uuid4(), name=n, color="#888888", kind="general") for n in tags]
    return OccurrenceOut(
        event_id=uuid.uuid4(),
        title="x",
        start_at=start,
        end_at=start,
        duration_hours=hours,
        is_recurring=False,
        costs=costs,
        tags=tag_refs,
    )


def _dt(y, m, d, h=9):
    return datetime(y, m, d, h, tzinfo=UTC)


def test_actual_absent_when_none_logged() -> None:
    result = aggregate([_occ(_dt(2026, 1, 5), 1.0, energy_est=5)], "day")
    b = result[0]
    # Estimated is present; actual and variance stay None (absent, not zero).
    assert b.totals.energy == Decimal("5")
    assert b.actual.energy is None
    assert b.variance.energy is None


def test_actual_and_variance_when_logged() -> None:
    result = aggregate([_occ(_dt(2026, 1, 5), 1.0, energy_est=5, energy_act=8)], "day")
    b = result[0]
    assert b.actual.energy == Decimal("8")
    assert b.variance.energy == Decimal("3")  # 8 - 5


def test_partial_actuals_across_occurrences_absent_not_zero() -> None:
    # Two occurrences in one bucket: one logs an actual, one does not.
    occ = [
        _occ(_dt(2026, 1, 5), 1.0, energy_est=5, energy_act=6),
        _occ(_dt(2026, 1, 5), 1.0, energy_est=3),  # no actual
    ]
    b = aggregate(occ, "day")[0]
    assert b.totals.energy == Decimal("8")  # estimates summed
    # Only the logged actual counts; the unlogged one is absent, not summed as 0.
    assert b.actual.energy == Decimal("6")
    assert b.variance.energy == Decimal("6") - Decimal("8")  # -2


def test_money_variance_independent_of_energy() -> None:
    occ = [_occ(_dt(2026, 1, 5), 1.0, energy_est=5, money_est=40, money_act=55)]
    b = aggregate(occ, "day")[0]
    assert b.actual.money == Decimal("55")
    assert b.variance.money == Decimal("15")
    # Energy had no actual logged.
    assert b.actual.energy is None
    assert b.variance.energy is None


def test_per_tag_variance() -> None:
    occ = [
        _occ(_dt(2026, 1, 5), 1.0, energy_est=5, energy_act=7, tags=("Family",)),
        _occ(_dt(2026, 1, 6), 1.0, energy_est=3, tags=("Work",)),
    ]
    result = aggregate(occ, "week", group_by_tag=True)
    bd = {b.tag: b for b in result[0].by_tag}
    assert bd["Family"].actual.energy == Decimal("7")
    assert bd["Family"].variance.energy == Decimal("2")
    # Work logged no actual -> absent.
    assert bd["Work"].actual.energy is None
    assert bd["Work"].variance.energy is None
