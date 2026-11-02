"""Tag request/response schemas."""

import uuid
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Tag default energy shares the signed per-event scale (restorative is negative); money is
# non-negative. Mirrors app.schemas.event.ENERGY_MIN/MAX so the form and API agree.
ENERGY_MIN = Decimal("-5")
ENERGY_MAX = Decimal("5")


def _check_defaults(default_energy: Decimal | None, default_money: Decimal | None) -> None:
    """Enforce the per-resource bounds on optional tag defaults."""
    if default_energy is not None and not (ENERGY_MIN <= default_energy <= ENERGY_MAX):
        raise ValueError(f"default energy must be between {ENERGY_MIN} and {ENERGY_MAX}")
    if default_money is not None and default_money < 0:
        raise ValueError("default money cannot be negative")


class TagCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    # Omit to get a distinct palette colour picked server-side (see tag_palette).
    color: str | None = Field(default=None, pattern="^#[0-9a-fA-F]{6}$")
    kind: str | None = Field(default="general", pattern="^(general|people)$")
    default_energy: Decimal | None = None
    default_money: Decimal | None = None

    @model_validator(mode="after")
    def _defaults_in_range(self) -> "TagCreate":
        _check_defaults(self.default_energy, self.default_money)
        return self


class TagUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    color: str = Field(default="#888888", pattern="^#[0-9a-fA-F]{6}$")
    kind: str | None = Field(default="general", pattern="^(general|people)$")
    default_energy: Decimal | None = None
    default_money: Decimal | None = None

    @model_validator(mode="after")
    def _defaults_in_range(self) -> "TagUpdate":
        _check_defaults(self.default_energy, self.default_money)
        return self


class TagOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    color: str
    kind: str | None
    default_energy: Decimal | None
    default_money: Decimal | None
