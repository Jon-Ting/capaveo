"""Budget-breach marker schema (a period exceeding a budget limit)."""

from decimal import Decimal

from pydantic import BaseModel


class BreachMarker(BaseModel):
    period: str
    resource_key: str
    tag: str | None = None
    limit: Decimal
    actual: Decimal
    overage: Decimal
