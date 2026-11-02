"""API tests for /aggregates/people-load: rank people-category tags by cost."""

WINDOW = {"start": "2026-01-01T00:00:00+00:00", "end": "2026-02-01T00:00:00+00:00"}


def _mk_event(client, start, end, energy="0", money="0", rrule=None, tag_ids=None):
    payload = {
        "title": "e",
        "start_at": start,
        "end_at": end,
        "costs": [
            {"resource_key": "energy", "estimated_amount": energy},
            {"resource_key": "money", "estimated_amount": money},
        ],
    }
    if rrule:
        payload["rrule"] = rrule
    if tag_ids:
        payload["tag_ids"] = tag_ids
    return client.post("/events", json=payload)


def _tag(client, name, kind="people", color="#123456"):
    return client.post("/tags", json={"name": name, "kind": kind, "color": color}).json()["id"]


def test_people_load_requires_auth(client) -> None:
    assert client.get("/aggregates/people-load", params=WINDOW).status_code == 401


def test_ranks_people_tags_by_energy_magnitude(auth_client) -> None:
    boss = _tag(auth_client, "Boss")
    family = _tag(auth_client, "Family")
    # Boss: 3 energy; Family: 5 energy (scale max) -> Family ranks first.
    _mk_event(
        auth_client, "2026-01-05T09:00:00+00:00", "2026-01-05T10:00:00+00:00", "3", tag_ids=[boss]
    )
    _mk_event(
        auth_client, "2026-01-06T09:00:00+00:00", "2026-01-06T11:00:00+00:00", "5", tag_ids=[family]
    )

    rows = auth_client.get("/aggregates/people-load", params=WINDOW).json()["rows"]
    assert [r["tag"] for r in rows] == ["Family", "Boss"]
    assert float(rows[0]["energy"]) == 5.0
    assert float(rows[0]["time"]) == 2.0
    assert rows[0]["occurrences"] == 1


def test_signed_energy_restorative_category(auth_client) -> None:
    rest = _tag(auth_client, "Partner")
    _mk_event(
        auth_client, "2026-01-05T09:00:00+00:00", "2026-01-05T10:00:00+00:00", "-5", tag_ids=[rest]
    )
    rows = auth_client.get("/aggregates/people-load", params=WINDOW).json()["rows"]
    assert float(rows[0]["energy"]) == -5.0  # net-restorative preserved


def test_non_people_tags_excluded(auth_client) -> None:
    project = _tag(auth_client, "ProjectX", kind="general")
    _mk_event(
        auth_client,
        "2026-01-05T09:00:00+00:00",
        "2026-01-05T10:00:00+00:00",
        "4",
        tag_ids=[project],
    )
    rows = auth_client.get("/aggregates/people-load", params=WINDOW).json()["rows"]
    assert rows == []


def test_multi_tag_occurrence_contributes_to_each_people_tag(auth_client) -> None:
    boss = _tag(auth_client, "Boss")
    family = _tag(auth_client, "Family")
    _mk_event(
        auth_client,
        "2026-01-05T09:00:00+00:00",
        "2026-01-05T10:00:00+00:00",
        "5",
        tag_ids=[boss, family],
    )
    rows = {
        r["tag"]: r
        for r in auth_client.get("/aggregates/people-load", params=WINDOW).json()["rows"]
    }
    assert float(rows["Boss"]["energy"]) == 5.0
    assert float(rows["Family"]["energy"]) == 5.0


def test_recurring_counted_per_occurrence(auth_client) -> None:
    boss = _tag(auth_client, "Boss")
    # Weekly 2-energy 1:1; 4 Mondays in January.
    _mk_event(
        auth_client,
        "2026-01-05T09:00:00+00:00",
        "2026-01-05T10:00:00+00:00",
        "2",
        rrule="FREQ=WEEKLY;BYDAY=MO",
        tag_ids=[boss],
    )
    row = auth_client.get("/aggregates/people-load", params=WINDOW).json()["rows"][0]
    assert row["occurrences"] == 4
    assert float(row["energy"]) == 8.0
    assert float(row["time"]) == 4.0


def test_date_range_filters(auth_client) -> None:
    boss = _tag(auth_client, "Boss")
    _mk_event(
        auth_client, "2026-03-05T09:00:00+00:00", "2026-03-05T10:00:00+00:00", "4", tag_ids=[boss]
    )  # outside the Jan window
    assert auth_client.get("/aggregates/people-load", params=WINDOW).json()["rows"] == []


def test_bad_window_rejected(auth_client) -> None:
    resp = auth_client.get(
        "/aggregates/people-load",
        params={"start": "2026-02-01T00:00:00+00:00", "end": "2026-01-01T00:00:00+00:00"},
    )
    assert resp.status_code == 400


def test_user_isolation(auth_client, db) -> None:
    """A second user's people-tagged events never appear in the first user's report."""
    from datetime import UTC, datetime

    from app.models.event import Event
    from app.models.tag import Tag
    from app.models.user import User

    boss = _tag(auth_client, "Boss")
    _mk_event(
        auth_client, "2026-01-05T09:00:00+00:00", "2026-01-05T10:00:00+00:00", "3", tag_ids=[boss]
    )

    # Second user with their own people tag + event, created directly in the DB
    # (the test client shares one cookie jar, so we don't log a second user in).
    other = User(email="rival@example.com", hashed_password="x")
    db.add(other)
    db.flush()
    rival_tag = Tag(user_id=other.id, name="Rival", kind="people")
    ev = Event(
        user_id=other.id,
        title="theirs",
        start_at=datetime(2026, 1, 7, 9, tzinfo=UTC),
        end_at=datetime(2026, 1, 7, 10, tzinfo=UTC),
        tags=[rival_tag],
    )
    db.add(ev)
    db.commit()

    rows = auth_client.get("/aggregates/people-load", params=WINDOW).json()["rows"]
    assert [r["tag"] for r in rows] == ["Boss"]
