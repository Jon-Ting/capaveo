"""Estimated-vs-actual variance in aggregation (absent-not-zero semantics)."""

import random
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.schemas.event import CostOut, OccurrenceOut, TagRef
from app.services.aggregation import aggregate

SYDNEY = "Australia/Sydney"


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


def test_variance_ignores_estimates_without_an_actual() -> None:
    # Two occurrences in one bucket: one logs an actual, one does not.
    occ = [
        _occ(_dt(2026, 1, 5), 1.0, energy_est=5, energy_act=6),
        _occ(_dt(2026, 1, 5), 1.0, energy_est=3),  # no actual
    ]
    b = aggregate(occ, "day")[0]
    assert b.totals.energy == Decimal("8")  # estimates summed
    # Only the logged actual counts; the unlogged one is absent, not summed as 0.
    assert b.actual.energy == Decimal("6")
    # The unlogged estimate isn't a miss: 6 - 5, not 6 - 8.
    assert b.variance.energy == Decimal("1")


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


def test_tag_variance_counts_only_events_with_actuals() -> None:
    """Two logged misses of +4 and +6 give +10, whatever the unlogged events estimated."""
    occ = [
        _occ(_dt(2026, 1, 5), 1.0, energy_est=2, energy_act=6, tags=("work",)),
        _occ(_dt(2026, 1, 6), 1.0, energy_est=3, energy_act=9, tags=("work",)),
        _occ(_dt(2026, 1, 7), 1.0, energy_est=5, tags=("work",)),
        _occ(_dt(2026, 1, 8), 1.0, energy_est=6, tags=("work",)),
    ]
    bucket = aggregate(occ, "week", group_by_tag=True)[0]
    work = bucket.by_tag[0]
    assert work.totals.energy == Decimal("16")
    assert work.actual.energy == Decimal("15")
    assert work.variance.energy == Decimal("10")  # (6 - 2) + (9 - 3)
    assert bucket.variance.energy == Decimal("10")


def _expected_variance(occurrences: list[OccurrenceOut], key: str) -> Decimal | None:
    """Σ(actual − estimate) over occurrences with an actual for `key`, or None if none."""
    misses = [
        c.actual_amount - c.estimated_amount
        for o in occurrences
        for c in o.costs
        if c.resource_key == key and c.actual_amount is not None
    ]
    return sum(misses, Decimal("0")) if misses else None


def _amount(rng: random.Random, low: int, high: int) -> Decimal:
    return Decimal(rng.randint(low * 100, high * 100)) / 100


def _has_label(occ: OccurrenceOut, label: str) -> bool:
    """Whether the occurrence lands in the tag breakdown row `label`."""
    names = {t.name for t in occ.tags}
    return label in names if names else label == "(untagged)"


def test_variance_property_matches_logged_misses_per_tag_and_total() -> None:
    """Property: bucket and tag variance equal Σ(actual − estimate) over logged occurrences.

    **Validates: task 1.4 acceptance (tag variance = Σ(actual − estimate) over events with
    actuals)**. Seeded, so every run checks the same 300 random weeks for a Sydney user.
    """
    rng = random.Random(1)
    monday = datetime(2026, 3, 30, tzinfo=ZoneInfo(SYDNEY))  # the week DST ends (5 Apr)
    for _ in range(300):
        occurrences = []
        for _ in range(rng.randint(1, 10)):
            start = monday + timedelta(minutes=rng.randint(0, 7 * 24 * 60 - 1))
            occurrences.append(
                _occ(
                    start.astimezone(UTC),
                    1.0,
                    energy_est=_amount(rng, -5, 5),
                    energy_act=_amount(rng, -5, 5) if rng.random() < 0.5 else None,
                    money_est=_amount(rng, 0, 100),
                    money_act=_amount(rng, 0, 100) if rng.random() < 0.5 else None,
                    tags=tuple(t for t in ("work", "family") if rng.random() < 0.5),
                )
            )

        # An event starting late on Sunday splits its *time* into the next week (D5),
        # which can add a second, empty-variance bucket; variance stays on the start
        # week, so assert against it.
        buckets = aggregate(occurrences, "week", group_by_tag=True, tz=SYDNEY)
        bucket = next(b for b in buckets if b.period == "2026-03-30")

        assert bucket.period == "2026-03-30"
        for key in ("energy", "money"):
            assert getattr(bucket.variance, key) == _expected_variance(occurrences, key)
            for row in bucket.by_tag:
                tagged = [o for o in occurrences if _has_label(o, row.tag)]
                assert getattr(row.variance, key) == _expected_variance(tagged, key)
