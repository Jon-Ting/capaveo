"""Account basics: change password and delete account with all its data (task 6.2)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.budget import Budget
from app.models.calendar_connection import CalendarConnection
from app.models.event import Event, EventCost
from app.models.occurrence_actual import OccurrenceActual
from app.models.resource_type import ResourceType
from app.models.synced_event import SyncedEvent
from app.models.tag import Tag
from app.models.user import User

from .conftest import register_and_login

PASSWORD = "supersecret1"


# --- change password -------------------------------------------------------


def test_change_password_succeeds_and_new_password_logs_in(client: TestClient) -> None:
    register_and_login(client, "jon@example.com", PASSWORD)
    resp = client.post(
        "/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "brandnewpass9"},
    )
    assert resp.status_code == 204
    # The session stays valid right after the change.
    assert client.get("/auth/me").status_code == 200
    # The old password no longer works; the new one does.
    client.cookies.clear()
    assert (
        client.post(
            "/auth/login", json={"email": "jon@example.com", "password": PASSWORD}
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/auth/login", json={"email": "jon@example.com", "password": "brandnewpass9"}
        ).status_code
        == 200
    )


def test_change_password_wrong_current_rejected(client: TestClient) -> None:
    register_and_login(client, "jon@example.com", PASSWORD)
    resp = client.post(
        "/auth/change-password",
        json={"current_password": "wrongpassword", "new_password": "brandnewpass9"},
    )
    assert resp.status_code == 400
    # The original password still works.
    client.cookies.clear()
    assert (
        client.post(
            "/auth/login", json={"email": "jon@example.com", "password": PASSWORD}
        ).status_code
        == 200
    )


def test_change_password_rejects_short_new_password(client: TestClient) -> None:
    register_and_login(client, "jon@example.com", PASSWORD)
    resp = client.post(
        "/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "short"},
    )
    assert resp.status_code == 422


def test_change_password_requires_auth(client: TestClient) -> None:
    resp = client.post(
        "/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "brandnewpass9"},
    )
    assert resp.status_code == 401


# --- delete account --------------------------------------------------------


def _seed_user_data(db: Session, user_id) -> None:
    """Give a user one event (with a cost, actual and tag), a budget and a connection."""
    energy = db.scalars(select(ResourceType).where(ResourceType.key == "energy")).one()
    now = datetime.now(UTC)
    tag = Tag(user_id=user_id, name="work")
    db.add(tag)
    event = Event(user_id=user_id, title="Standup", start_at=now, end_at=now + timedelta(hours=1))
    event.costs.append(EventCost(resource_type=energy, estimated_amount=Decimal("3")))
    event.tags.append(tag)
    db.add(event)
    db.flush()
    db.add(
        OccurrenceActual(
            event_id=event.id,
            occurrence_start=now,
            resource_type_id=energy.id,
            actual_amount=Decimal("4"),
        )
    )
    db.add(
        Budget(
            user_id=user_id,
            resource_type_id=energy.id,
            granularity="week",
            limit_amount=Decimal("10"),
        )
    )
    conn = CalendarConnection(
        user_id=user_id,
        provider="google",
        external_account="jon@gmail.com",
        calendar_id="primary",
        encrypted_refresh_token=b"x",
    )
    db.add(conn)
    db.flush()
    db.add(SyncedEvent(connection_id=conn.id, event_id=event.id, external_uid="g1"))
    db.commit()


def _counts(db: Session, user_id) -> dict[str, int]:
    return {
        "users": db.scalar(select(func.count()).select_from(User).where(User.id == user_id)),
        "events": db.scalar(
            select(func.count()).select_from(Event).where(Event.user_id == user_id)
        ),
        "tags": db.scalar(select(func.count()).select_from(Tag).where(Tag.user_id == user_id)),
        "budgets": db.scalar(
            select(func.count()).select_from(Budget).where(Budget.user_id == user_id)
        ),
        "connections": db.scalar(
            select(func.count())
            .select_from(CalendarConnection)
            .where(CalendarConnection.user_id == user_id)
        ),
        "costs": db.scalar(select(func.count()).select_from(EventCost)),
        "actuals": db.scalar(select(func.count()).select_from(OccurrenceActual)),
        "synced": db.scalar(select(func.count()).select_from(SyncedEvent)),
    }


def test_delete_account_removes_user_and_all_data(client: TestClient, db: Session) -> None:
    register_and_login(client, "jon@example.com", PASSWORD)
    user_id = db.scalars(select(User.id).where(User.email == "jon@example.com")).one()
    _seed_user_data(db, user_id)
    before = _counts(db, user_id)
    assert before["events"] == 1 and before["tags"] == 1 and before["budgets"] == 1
    assert before["connections"] == 1 and before["costs"] == 1 and before["actuals"] == 1
    assert before["synced"] == 1

    resp = client.post("/auth/delete-account", json={"password": PASSWORD})
    assert resp.status_code == 204

    after = _counts(db, user_id)
    assert after == {k: 0 for k in after}


def test_delete_account_wrong_password_rejected(client: TestClient, db: Session) -> None:
    register_and_login(client, "jon@example.com", PASSWORD)
    resp = client.post("/auth/delete-account", json={"password": "nope"})
    assert resp.status_code == 400
    assert (
        db.scalar(select(func.count()).select_from(User).where(User.email == "jon@example.com"))
        == 1
    )


def test_delete_account_clears_cookie_and_requires_auth_after(client: TestClient) -> None:
    register_and_login(client, "jon@example.com", PASSWORD)
    client.post("/auth/delete-account", json={"password": PASSWORD})
    client.cookies.clear()
    assert client.get("/auth/me").status_code == 401


def test_delete_account_requires_auth(client: TestClient) -> None:
    assert client.post("/auth/delete-account", json={"password": PASSWORD}).status_code == 401


def test_delete_account_leaves_other_users_untouched(client: TestClient, db: Session) -> None:
    register_and_login(client, "jon@example.com", PASSWORD)
    jon_id = db.scalars(select(User.id).where(User.email == "jon@example.com")).one()
    _seed_user_data(db, jon_id)

    # A second user with their own data must survive jon's deletion.
    other = User(email="other@example.com", hashed_password="x")
    db.add(other)
    db.flush()
    _seed_user_data(db, other.id)
    other_id = other.id

    client.post("/auth/delete-account", json={"password": PASSWORD})

    assert _counts(db, jon_id)["users"] == 0
    assert _counts(db, other_id) == {
        "users": 1,
        "events": 1,
        "tags": 1,
        "budgets": 1,
        "connections": 1,
        "costs": 1,
        "actuals": 1,
        "synced": 1,
    }
