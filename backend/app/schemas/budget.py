"""Budget request/response schemas."""

import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Granularity = Literal["day", "week", "month", "year"]


class BudgetBase(BaseModel):
    resource_key: str = Field(pattern="^(time|energy|money)$")
    granularity: Granularity
    limit_amount: Decimal = Field(ge=0)
    tag_id: uuid.UUID | None = None


class BudgetCreate(BudgetBase):
    pass


class BudgetUpdate(BudgetBase):
    pass


class BudgetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    resource_key: str
    granularity: str
    limit_amount: Decimal
    tag_id: uuid.UUID | None
