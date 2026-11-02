"""Seed per-tag default costs onto an event that doesn't estimate a resource itself.

Shared by event creation and inbound sync so a tagged event (and, once synced events carry
tags, a synced one) never arrives with no costs. Rule: for each resource (energy, money), if
the event has no explicit estimate, seed it with the sum of that resource's defaults across the
event's tags; a resource already estimated by the user is left untouched. Energy is clamped to
the signed −5..+5 scale after summing.
"""

from decimal import Decimal

from sqlalchemy.orm import Session

from app.models.event import Event, EventCost
from app.models.tag import Tag
from app.repositories.resource_types import resource_type_by_key
from app.schemas.event import ENERGY_MAX, ENERGY_MIN


def _summed_default(tags: list[Tag], attr: str) -> Decimal | None:
    """Sum one resource's defaults over the tags; None when no tag sets it."""
    values = [getattr(t, attr) for t in tags if getattr(t, attr) is not None]
    return sum(values, Decimal("0")) if values else None


def apply_tag_defaults(db: Session, event: Event) -> None:
    """Fill in missing energy/money estimates from the event's tags' defaults.

    Call after the event's explicit costs and tags are set. Resources the user already
    estimated keep their value; untouched resources are seeded from the summed tag defaults.
    """
    if not event.tags:
        return
    estimated = {c.resource_type_id for c in event.costs}
    seeds = {
        "energy": _summed_default(event.tags, "default_energy"),
        "money": _summed_default(event.tags, "default_money"),
    }
    for key, amount in seeds.items():
        if amount is None:
            continue
        rt = resource_type_by_key(db, key)
        if rt is None or rt.id in estimated:
            continue
        if key == "energy":
            amount = max(ENERGY_MIN, min(ENERGY_MAX, amount))
        event.costs.append(EventCost(resource_type_id=rt.id, estimated_amount=amount))
