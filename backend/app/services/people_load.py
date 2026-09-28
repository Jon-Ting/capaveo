"""People-category load: rank people-kind tags by the resources they consume.

The product proxies a burnout trigger — "a certain category of people" — through
the Energy measure and the tag dimension. This turns per-tag aggregation into a
direct answer: over a window, which people-categories cost the most time, energy,
and money? Energy stays signed, so a net-restorative category surfaces as such.

Operates on expanded occurrences (load over a window), so a recurring event
contributes once per occurrence — consistent with the per-period load views and
deliberately unlike calibration (which is event-level).
"""

from dataclasses import dataclass
from decimal import Decimal

from app.schemas.event import OccurrenceOut
from app.schemas.people_load import PeopleLoadReport, PeopleLoadRow

PEOPLE_KIND = "people"


@dataclass
class _Accumulator:
    color: str
    time: Decimal = Decimal("0")
    energy: Decimal = Decimal("0")
    money: Decimal = Decimal("0")
    occurrences: int = 0

    def add(self, occ: OccurrenceOut) -> None:
        self.time += Decimal(str(occ.duration_hours))
        self.occurrences += 1
        for cost in occ.costs:
            if cost.resource_key == "energy":
                self.energy += cost.estimated_amount
            elif cost.resource_key == "money":
                self.money += cost.estimated_amount


def people_load(occurrences: list[OccurrenceOut]) -> PeopleLoadReport:
    """Sum resources per people-kind tag; sort by energy magnitude, biggest first.

    A multi-tagged occurrence contributes to each of its people tags (consistent
    with per-tag aggregation elsewhere). Occurrences with no people tag are
    ignored — this view is specifically about people-categories.
    """
    by_tag: dict[str, _Accumulator] = {}
    for occ in occurrences:
        for tag in occ.tags:
            if tag.kind != PEOPLE_KIND:
                continue
            acc = by_tag.get(tag.name)
            if acc is None:
                acc = _Accumulator(color=tag.color)
                by_tag[tag.name] = acc
            acc.add(occ)

    rows = [
        PeopleLoadRow(
            tag=name,
            color=acc.color,
            time=acc.time,
            energy=acc.energy,
            money=acc.money,
            occurrences=acc.occurrences,
        )
        for name, acc in by_tag.items()
    ]
    # Biggest energy demand first; magnitude so a large restorative category also
    # ranks high. Tie-break on name for a stable, deterministic order.
    rows.sort(key=lambda r: (-abs(r.energy), r.tag))
    return PeopleLoadReport(rows=rows)
