"""Aggregation response schemas."""

from decimal import Decimal

from pydantic import BaseModel


class ResourceTotals(BaseModel):
    time: Decimal
    energy: Decimal
    money: Decimal


class TagBreakdown(BaseModel):
    tag: str
    totals: ResourceTotals


class AggregateBucket(BaseModel):
    period: str
    totals: ResourceTotals
    by_tag: list[TagBreakdown] | None = None
