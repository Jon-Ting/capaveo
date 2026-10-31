"""Estimation-calibration analytics: how biased are the user's estimates?

Operates at the OCCURRENCE level. Actuals are logged per occurrence (`occurrence_actuals`), so
each occurrence and resource with a logged actual is one sample, paired with the event's
estimate for that resource (0 if it has none). An actual whose occurrence was cancelled or
moved away doesn't count, as in the load views.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from app.models.event import Event
from app.repositories.resource_types import resource_key_map
from app.schemas.calibration import (
    CalibrationReportOut,
    CalibrationStatOut,
    TagCalibrationOut,
)
from app.services.occurrence_actuals import live_actuals
from app.services.recurrence import as_utc

# Resources with an estimate/actual pair (time is derived from duration).
CALIBRATED_RESOURCE_KEYS = ("energy", "money")
UNTAGGED_LABEL = "(untagged)"


@dataclass
class _Sample:
    estimated: Decimal
    actual: Decimal


def _in_range(instant: datetime, start: datetime | None, end: datetime | None) -> bool:
    """Whether an occurrence start falls in [start, end] (naive bounds are read as UTC)."""
    instant = as_utc(instant)
    if start is not None and instant < as_utc(start):
        return False
    if end is not None and instant > as_utc(end):
        return False
    return True


def _stat(resource_key: str, samples: Sequence[_Sample]) -> CalibrationStatOut | None:
    """Reduce samples to a calibration stat, or None if there are no samples."""
    if not samples:
        return None
    n = len(samples)
    total_est = sum((s.estimated for s in samples), Decimal("0"))
    total_act = sum((s.actual for s in samples), Decimal("0"))
    mean_signed = (total_act - total_est) / n

    # Percentage error per sample, skipping zero-estimate rows (no division by zero).
    pct_errors = [(s.actual - s.estimated) / s.estimated for s in samples if s.estimated != 0]
    mean_pct = sum(pct_errors, Decimal("0")) / len(pct_errors) if pct_errors else None
    return CalibrationStatOut(
        resource_key=resource_key,
        sample_count=n,
        total_estimated=total_est,
        total_actual=total_act,
        mean_signed_error=mean_signed,
        mean_pct_error=mean_pct,
    )


def _estimates(event: Event, key_map: dict[int, str]) -> dict[str, Decimal]:
    """The event's estimate per resource key (the first row wins if one is repeated)."""
    estimates: dict[str, Decimal] = {}
    for cost in event.costs:
        estimates.setdefault(key_map[cost.resource_type_id], cost.estimated_amount)
    return estimates


def calibrate(
    events: Iterable[Event],
    key_map: dict[int, str],
    start: datetime | None = None,
    end: datetime | None = None,
) -> CalibrationReportOut:
    """Build per-resource and per-tag calibration stats from occurrences with logged actuals.

    `start` and `end` limit the samples to occurrences starting in that range.
    """
    by_resource: dict[str, list[_Sample]] = defaultdict(list)
    by_tag: dict[str, dict[str, list[_Sample]]] = defaultdict(lambda: defaultdict(list))

    for event in events:
        actuals = live_actuals(event)
        if not actuals:
            continue
        tag_labels = [t.name for t in event.tags] or [UNTAGGED_LABEL]
        estimates = _estimates(event, key_map)
        for actual in actuals:
            resource_key = key_map.get(actual.resource_type_id)
            if resource_key not in CALIBRATED_RESOURCE_KEYS:
                continue
            if not _in_range(actual.occurrence_start, start, end):
                continue
            sample = _Sample(
                estimated=estimates.get(resource_key, Decimal("0")), actual=actual.actual_amount
            )
            by_resource[resource_key].append(sample)
            for label in tag_labels:
                by_tag[label][resource_key].append(sample)

    resource_stats = [
        stat
        for key in CALIBRATED_RESOURCE_KEYS
        if (stat := _stat(key, by_resource.get(key, []))) is not None
    ]

    tag_reports: list[TagCalibrationOut] = []
    for label in sorted(by_tag):
        stats = [
            stat
            for key in CALIBRATED_RESOURCE_KEYS
            if (stat := _stat(key, by_tag[label].get(key, []))) is not None
        ]
        if stats:
            tag_reports.append(TagCalibrationOut(tag=label, stats=stats))

    return CalibrationReportOut(by_resource=resource_stats, by_tag=tag_reports)


def calibrate_for_user(db, events, start=None, end=None) -> CalibrationReportOut:
    """Convenience wrapper resolving the resource-key map from the session."""
    return calibrate(events, resource_key_map(db), start, end)
