"""Event request/response schemas."""

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.timezone import TimeZoneName

# Resource keys that the user supplies directly (Time is derived from duration).
INPUT_RESOURCE_KEYS = ("energy", "money")


class CostIn(BaseModel):
    """An estimated cost for one resource. Actuals are logged per occurrence instead."""

    # Reject an old client's `actual_amount` loudly rather than dropping it unsaved.
    model_config = ConfigDict(extra="forbid")

    resource_key: str = Field(pattern="^(energy|money)$")
    estimated_amount: Decimal

    @model_validator(mode="after")
    def _money_non_negative(self) -> "CostIn":
        if self.resource_key == "money" and self.estimated_amount < 0:
            raise ValueError("money cost cannot be negative")
        return self


class EventBase(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    description: str | None = None
    start_at: datetime
    end_at: datetime
    all_day: bool = False
    # The zone a series repeats in. Omitted: the user's zone on create, unchanged on update.
    tz: TimeZoneName | None = None

    @model_validator(mode="after")
    def _end_after_start(self) -> "EventBase":
        if self.end_at < self.start_at:
            raise ValueError("end_at must be on or after start_at")
        return self


class EventCreate(EventBase):
    rrule: str | None = Field(default=None, max_length=1024)
    costs: list[CostIn] = Field(default_factory=list)
    tag_ids: list[uuid.UUID] = Field(default_factory=list)


class EventUpdate(EventBase):
    """Full replacement of mutable fields, costs, and tags (an omitted tz is kept)."""

    rrule: str | None = Field(default=None, max_length=1024)
    costs: list[CostIn] = Field(default_factory=list)
    tag_ids: list[uuid.UUID] = Field(default_factory=list)


class EstimateOut(BaseModel):
    """An event's estimate for one resource."""

    resource_key: str
    estimated_amount: Decimal


class CostOut(EstimateOut):
    """One occurrence's estimate plus the actual logged for that occurrence, if any."""

    actual_amount: Decimal | None = None


class TagRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    color: str
    kind: str | None = None


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    description: str | None
    start_at: datetime
    end_at: datetime
    all_day: bool
    tz: str
    rrule: str | None = None
    duration_hours: float
    costs: list[EstimateOut]
    tags: list[TagRef]


class OccurrenceOut(BaseModel):
    """A single materialized occurrence of an event within a query window."""

    event_id: uuid.UUID
    title: str
    start_at: datetime
    end_at: datetime
    all_day: bool = False
    duration_hours: float
    is_recurring: bool
    costs: list[CostOut]
    tags: list[TagRef]


class CancelOccurrenceIn(BaseModel):
    occurrence_start: datetime


class ImportRowError(BaseModel):
    row: int
    reason: str


class ImportSummaryOut(BaseModel):
    imported: int
    skipped: int
    errors: list[ImportRowError]
