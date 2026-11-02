"""Forward capacity-forecast response schemas."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.aggregate import ResourceTotals
from app.schemas.budget_breach import BreachMarker

ForecastGranularity = Literal["day", "week", "month"]
ForecastResourceKey = Literal["time", "energy", "money"]
ForecastStatus = Literal["within", "near", "over", "manageable", "heavy", "restorative", "building"]
ForecastBasis = Literal["budget", "sustainable", "baseline", "building"]


class ForecastAssessment(BaseModel):
    """One resource's capacity signal for a projected period."""

    resource_key: ForecastResourceKey
    status: ForecastStatus
    basis: ForecastBasis
    tag: str | None = None
    amount: Decimal
    # Budget limit, sustainable level (scaled to the period), or historical average,
    # depending on `basis`.
    anchor: Decimal | None = None


class ForecastPeriod(BaseModel):
    """One projected full period with totals and capacity signals."""

    period: str
    totals: ResourceTotals
    assessments: list[ForecastAssessment] = Field(default_factory=list)
    breaches: list[BreachMarker] = Field(default_factory=list)


class ForecastSummary(BaseModel):
    """A bounded forward projection and its recent historical baseline."""

    granularity: ForecastGranularity
    start: datetime
    end: datetime
    baseline: ResourceTotals | None = None
    periods: list[ForecastPeriod]
