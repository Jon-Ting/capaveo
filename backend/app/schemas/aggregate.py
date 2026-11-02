"""Aggregation response schemas."""

from decimal import Decimal

from pydantic import BaseModel

from app.schemas.budget_breach import BreachMarker


class ResourceTotals(BaseModel):
    time: Decimal
    energy: Decimal
    money: Decimal
    # Energy is signed: the net is `energy`, split here into its two components.
    # `energy_draining` sums the positive (draining) occurrences, `energy_restorative`
    # the negative (restorative) ones kept negative, so draining + restorative == net.
    energy_draining: Decimal = Decimal("0")
    energy_restorative: Decimal = Decimal("0")


class ActualTotals(BaseModel):
    """Logged-actual totals for user-entered resources.

    A resource is None when no occurrence in the bucket logged an actual for it
    (absent, not zero), so variance is only reported where actuals exist. Time is
    derived from duration and has no separate actual.
    """

    energy: Decimal | None = None
    money: Decimal | None = None


class ResourceVariance(BaseModel):
    """Σ(actual − estimate) over the occurrences that logged an actual; None where none did."""

    energy: Decimal | None = None
    money: Decimal | None = None


class TagBreakdown(BaseModel):
    tag: str
    totals: ResourceTotals
    actual: ActualTotals | None = None
    variance: ResourceVariance | None = None


class AggregateBucket(BaseModel):
    period: str
    totals: ResourceTotals
    actual: ActualTotals | None = None
    variance: ResourceVariance | None = None
    # Occurrences starting in this period; 0 for a period with no events.
    occurrence_count: int = 0
    # Average over the last N periods (this one included), with empty periods as zero.
    # None unless a rolling window was requested.
    rolling: ResourceTotals | None = None
    by_tag: list[TagBreakdown] | None = None
    # Budget breaches for this period; None unless breach evaluation was requested.
    breaches: list[BreachMarker] | None = None
