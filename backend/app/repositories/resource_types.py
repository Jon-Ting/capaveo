"""Resource type lookups (cached per-session by key)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.resource_type import ResourceType


def resource_type_by_key(db: Session, key: str) -> ResourceType | None:
    """Return the resource type with the given key, or None."""
    return db.scalars(select(ResourceType).where(ResourceType.key == key)).first()


def resource_key_map(db: Session) -> dict[int, str]:
    """Map resource_type.id -> key for serialization."""
    return {rt.id: rt.key for rt in db.scalars(select(ResourceType)).all()}
