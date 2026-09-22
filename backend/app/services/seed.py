"""Seed data for resource types."""

from sqlalchemy.orm import Session

from app.models.resource_type import ResourceType

# key, label, unit, is_derived_from_duration, allows_negative
RESOURCE_TYPES: list[tuple[str, str, str, bool, bool]] = [
    ("time", "Time", "hours", True, False),
    ("energy", "Energy", "points", False, True),
    ("money", "Money", "currency", False, False),
]


def seed_resource_types(db: Session) -> None:
    """Insert the three resource types if absent (idempotent)."""
    existing = {rt.key for rt in db.query(ResourceType).all()}
    for key, label, unit, derived, negative in RESOURCE_TYPES:
        if key not in existing:
            db.add(
                ResourceType(
                    key=key,
                    label=label,
                    unit=unit,
                    is_derived_from_duration=derived,
                    allows_negative=negative,
                )
            )
    db.commit()
