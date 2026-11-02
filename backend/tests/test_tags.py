"""Tag update/delete and isolation tests."""

from tests.conftest import register_and_login


def test_tags_require_auth(client) -> None:
    assert client.get("/tags").status_code == 401


def test_update_tag(auth_client) -> None:
    tid = auth_client.post("/tags", json={"name": "Work"}).json()["id"]
    resp = auth_client.put(
        f"/tags/{tid}", json={"name": "Deep work", "color": "#123456", "kind": "people"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "Deep work"
    assert body["color"] == "#123456"
    assert body["kind"] == "people"


def test_update_tag_duplicate_name_rejected(auth_client) -> None:
    auth_client.post("/tags", json={"name": "A"})
    tid = auth_client.post("/tags", json={"name": "B"}).json()["id"]
    # Renaming B to A collides.
    assert auth_client.put(f"/tags/{tid}", json={"name": "A"}).status_code == 409


def test_delete_tag(auth_client) -> None:
    tid = auth_client.post("/tags", json={"name": "Temp"}).json()["id"]
    assert auth_client.delete(f"/tags/{tid}").status_code == 204
    names = [t["name"] for t in auth_client.get("/tags").json()]
    assert "Temp" not in names


def test_delete_tag_unlinks_from_event(auth_client) -> None:
    tid = auth_client.post("/tags", json={"name": "Linked"}).json()["id"]
    eid = auth_client.post(
        "/events",
        json={
            "title": "E",
            "start_at": "2026-01-05T09:00:00+00:00",
            "end_at": "2026-01-05T10:00:00+00:00",
            "tag_ids": [tid],
        },
    ).json()["id"]
    assert auth_client.delete(f"/tags/{tid}").status_code == 204
    # Event still exists, now with no tags.
    assert auth_client.get(f"/events/{eid}").json()["tags"] == []


def test_tag_isolation(client) -> None:
    register_and_login(client, "a@example.com")
    tid = client.post("/tags", json={"name": "Mine"}).json()["id"]
    client.post("/auth/logout")
    client.cookies.clear()

    register_and_login(client, "b@example.com")
    assert client.put(f"/tags/{tid}", json={"name": "Hijack"}).status_code == 404
    assert client.delete(f"/tags/{tid}").status_code == 404


def test_update_missing_tag_404(auth_client) -> None:
    import uuid

    assert auth_client.put(f"/tags/{uuid.uuid4()}", json={"name": "X"}).status_code == 404


def test_new_tags_get_distinct_palette_colors(auth_client) -> None:
    # Without an explicit colour, tags cycle through the palette instead of all being grey.
    colors = [auth_client.post("/tags", json={"name": f"T{i}"}).json()["color"] for i in range(3)]
    assert colors[0] != "#888888"
    assert len(set(colors)) == 3


def test_explicit_color_is_respected(auth_client) -> None:
    body = auth_client.post("/tags", json={"name": "Fixed", "color": "#123456"}).json()
    assert body["color"] == "#123456"


def test_create_tag_with_defaults(auth_client) -> None:
    body = auth_client.post(
        "/tags", json={"name": "Gym", "default_energy": "-2", "default_money": "15"}
    ).json()
    assert body["default_energy"] == "-2.00"
    assert body["default_money"] == "15.00"


def test_tag_defaults_optional(auth_client) -> None:
    body = auth_client.post("/tags", json={"name": "Plain"}).json()
    assert body["default_energy"] is None
    assert body["default_money"] is None


def test_update_tag_defaults(auth_client) -> None:
    tid = auth_client.post("/tags", json={"name": "Work"}).json()["id"]
    body = auth_client.put(
        f"/tags/{tid}",
        json={"name": "Work", "default_energy": "3", "default_money": "0"},
    ).json()
    assert body["default_energy"] == "3.00"
    assert body["default_money"] == "0.00"


def test_update_tag_clears_defaults_when_omitted(auth_client) -> None:
    # TagUpdate is a full replace, so omitting the defaults clears them.
    tid = auth_client.post("/tags", json={"name": "W", "default_energy": "2"}).json()["id"]
    body = auth_client.put(f"/tags/{tid}", json={"name": "W"}).json()
    assert body["default_energy"] is None


def test_default_energy_out_of_scale_rejected(auth_client) -> None:
    for amount in ("6", "-5.5"):
        resp = auth_client.post("/tags", json={"name": f"T{amount}", "default_energy": amount})
        assert resp.status_code == 422
        assert "default energy must be between" in resp.text


def test_default_money_negative_rejected(auth_client) -> None:
    resp = auth_client.post("/tags", json={"name": "Neg", "default_money": "-1"})
    assert resp.status_code == 422
    assert "default money cannot be negative" in resp.text
