"""Estimation-calibration analytics: how biased are the user's estimates?

Operates at the EVENT level, not the occurrence level. A recurring event stores one
estimated/actual pair; expanding it into occurrences would multiply a single logged actual
across N occurrences and distort the bias. So each event cost with a logged actual is one
sample, counted once.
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

# Resources with an estimate/actual pair (time is derived from duration).
CALIBRATED_RESOURCE_KEYS = ("energy", "money")
UNTAGGED_LABEL = "(untagged)"


@dataclass
class _Sample:
    estimated: Decimal
    actual: Decimal


def _in_range(event: Event, start: datetime | None, end: datetime | None) -> bool:
    if start is not None and event.start_at < start:
        return False
    if end is not None and event.start_at > end:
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


def calibrate(
    events: Iterable[Event],
    key_map: dict[int, str],
    start: datetime | None = None,
    end: datetime | None = None,
) -> CalibrationReportOut:
    """Build per-resource and per-tag calibration stats from events with logged actuals."""
    by_resource: dict[str, list[_Sample]] = defaultdict(list)
    by_tag: dict[str, dict[str, list[_Sample]]] = defaultdict(lambda: defaultdict(list))

    for event in events:
        if not _in_range(event, start, end):
            continue
        tag_labels = [t.name for t in event.tags] or [UNTAGGED_LABEL]
        for cost in event.costs:
            resource_key = key_map.get(cost.resource_type_id)
            if resource_key not in CALIBRATED_RESOURCE_KEYS:
                continue
            if cost.actual_amount is None:  # absent, not zero -> not a data point
                continue
            sample = _Sample(estimated=cost.estimated_amount, actual=cost.actual_amount)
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
