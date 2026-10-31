"""Request/response schemas for actuals logged against one occurrence."""

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

# NUMERIC(12, 2) holds up to 10 integer digits; larger values would fail in the database.
_AMOUNT_LIMIT = Decimal("1e10")


class ActualIn(BaseModel):
    """What one resource really cost for the occurrence (energy is signed, money isn't)."""

    resource_key: str = Field(pattern="^(energy|money)$")
    actual_amount: Decimal = Field(gt=-_AMOUNT_LIMIT, lt=_AMOUNT_LIMIT)

    @model_validator(mode="after")
    def _money_non_negative(self) -> "ActualIn":
        if self.resource_key == "money" and self.actual_amount < 0:
            raise ValueError("money actual cannot be negative")
        return self


class OccurrenceActualsIn(BaseModel):
    """The complete actuals of one occurrence: a resource left out has no actual."""

    occurrence_start: datetime
    actuals: list[ActualIn] = Field(default_factory=list)

    @model_validator(mode="after")
    def _one_per_resource(self) -> "OccurrenceActualsIn":
        keys = [a.resource_key for a in self.actuals]
        if len(keys) != len(set(keys)):
            raise ValueError("each resource can have only one actual")
        return self


class ActualOut(BaseModel):
    resource_key: str
    actual_amount: Decimal


class OccurrenceActualsOut(BaseModel):
    """The actuals logged for one occurrence of an event."""

    event_id: uuid.UUID
    occurrence_start: datetime
    actuals: list[ActualOut]
