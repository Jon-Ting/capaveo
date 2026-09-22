"""Schema, seed, and constraint tests for the data model."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.event import Event, EventCost
from app.models.resource_type import ResourceType
from app.models.tag import Tag
from app.models.user import User
from app.repositories.events import get_event, list_events


def _make_user(db, email="a@example.com") -> User:
    user = User(email=email, hashed_password="x")
    db.add(user)
    db.flush()
    return user


def _rt(db, key: str) -> ResourceType:
    return db.scalars(select(ResourceType).where(ResourceType.key == key)).one()


def test_resource_types_seeded(db) -> None:
    keys = {rt.key for rt in db.scalars(select(ResourceType)).all()}
    assert keys == {"time", "energy", "money"}


def test_resource_type_flags(db) -> None:
    time_rt = _rt(db, "time")
    energy_rt = _rt(db, "energy")
    money_rt = _rt(db, "money")
    assert time_rt.is_derived_from_duration is True
    assert energy_rt.allows_negative is True
    assert money_rt.allows_negative is False


def test_energy_cost_allows_negative(db) -> None:
    """Restorative events carry negative energy — must persist."""
    user = _make_user(db)
    now = datetime.now(UTC)
    event = Event(user_id=user.id, title="Rest", start_at=now, end_at=now + timedelta(hours=1))
    event.costs.append(EventCost(resource_type=_rt(db, "energy"), estimated_amount=Decimal("-5")))
    db.add(event)
    db.flush()
    stored = db.scalars(select(EventCost)).one()
    assert stored.estimated_amount == Decimal("-5")


def test_tag_name_unique_per_user(db) -> None:
    user = _make_user(db)
    db.add(Tag(user_id=user.id, name="Family"))
    db.flush()
    db.add(Tag(user_id=user.id, name="Family"))
    with pytest.raises(IntegrityError):
        db.flush()


def test_same_tag_name_across_users_ok(db) -> None:
    u1 = _make_user(db, "u1@example.com")
    u2 = _make_user(db, "u2@example.com")
    db.add(Tag(user_id=u1.id, name="Family"))
    db.add(Tag(user_id=u2.id, name="Family"))
    db.flush()  # no error


def test_repository_scopes_by_user(db) -> None:
    """A user must never see another user's events."""
    u1 = _make_user(db, "owner@example.com")
    u2 = _make_user(db, "other@example.com")
    now = datetime.now(UTC)
    ev = Event(user_id=u1.id, title="Mine", start_at=now, end_at=now + timedelta(hours=1))
    db.add(ev)
    db.flush()

    assert len(list_events(db, u1.id)) == 1
    assert len(list_events(db, u2.id)) == 0
    # u2 cannot fetch u1's event by id
    assert get_event(db, u2.id, ev.id) is None
    assert get_event(db, u1.id, ev.id) is not None


def test_end_before_start_rejected(db) -> None:
    user = _make_user(db)
    now = datetime.now(UTC)
    db.add(Event(user_id=user.id, title="Bad", start_at=now, end_at=now - timedelta(hours=1)))
    with pytest.raises(IntegrityError):
        db.flush()


def test_unknown_user_id_returns_nothing(db) -> None:
    assert list_events(db, uuid.uuid4()) == []
