"""Compare aggregated load against budgets and flag overload breaches."""

from collections.abc import Sequence
from decimal import Decimal

from app.models.budget import Budget
from app.repositories.resource_types import resource_key_map
from app.schemas.aggregate import AggregateBucket
from app.schemas.budget_breach import BreachMarker
from app.services.aggregation import Granularity


def _resource_amount(totals, resource_key: str) -> Decimal:
    return getattr(totals, resource_key)


def evaluate_breaches(
    buckets: list[AggregateBucket],
    budgets: Sequence[Budget],
    granularity: Granularity,
    resource_key_by_id: dict[int, str],
) -> list[BreachMarker]:
    """Return a breach marker for every (period, budget) where load exceeds the limit.

    Only budgets matching the requested granularity apply. Global budgets are compared
    against each bucket's totals; tag-scoped budgets against that tag's breakdown (matched
    by tag name, since breakdown buckets are keyed by name).
    """
    applicable = [b for b in budgets if b.granularity == granularity]
    if not applicable:
        return []

    markers: list[BreachMarker] = []
    for budget in applicable:
        resource_key = resource_key_by_id.get(budget.resource_type_id)
        if resource_key is None:
            continue
        limit = budget.limit_amount
        tag_name = budget.tag.name if budget.tag is not None else None
        for bucket in buckets:
            actual = _bucket_amount(bucket, resource_key, tag_name)
            if actual is None or actual <= limit:
                continue
            markers.append(
                BreachMarker(
                    period=bucket.period,
                    resource_key=resource_key,
                    tag=tag_name,
                    limit=limit,
                    actual=actual,
                    overage=actual - limit,
                )
            )
    return markers


def _bucket_amount(
    bucket: AggregateBucket, resource_key: str, tag_name: str | None
) -> Decimal | None:
    """Estimated load for a resource in a bucket, optionally restricted to one tag."""
    if tag_name is None:
        return _resource_amount(bucket.totals, resource_key)
    for bd in bucket.by_tag or []:
        if bd.tag == tag_name:
            return _resource_amount(bd.totals, resource_key)
    return None  # tag not present in this period -> no breach


def build_resource_key_map(db) -> dict[int, str]:
    """Expose the id->key map for callers evaluating breaches."""
    return resource_key_map(db)
