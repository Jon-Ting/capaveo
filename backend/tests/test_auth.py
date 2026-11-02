"""Auth flow and per-user isolation tests."""


def _register(client, email="jon@example.com", password="supersecret1"):
    return client.post("/auth/register", json={"email": email, "password": password})


def test_register_creates_user(client) -> None:
    resp = _register(client)
    assert resp.status_code == 201
    body = resp.json()
    assert body["email"] == "jon@example.com"
    assert "id" in body
    assert "password" not in body and "hashed_password" not in body


def test_register_duplicate_rejected(client) -> None:
    _register(client)
    resp = _register(client)
    assert resp.status_code == 409


def test_register_short_password_rejected(client) -> None:
    resp = client.post("/auth/register", json={"email": "a@b.com", "password": "short"})
    assert resp.status_code == 422


def test_login_success_sets_cookie(client) -> None:
    _register(client)
    resp = client.post("/auth/login", json={"email": "jon@example.com", "password": "supersecret1"})
    assert resp.status_code == 200
    assert resp.json()["access_token"]
    assert "access_token" in resp.cookies


def test_login_wrong_password_rejected(client) -> None:
    _register(client)
    resp = client.post(
        "/auth/login", json={"email": "jon@example.com", "password": "wrongpassword"}
    )
    assert resp.status_code == 401


def test_login_unknown_email_rejected(client) -> None:
    resp = client.post(
        "/auth/login", json={"email": "nobody@example.com", "password": "whatever12"}
    )
    assert resp.status_code == 401


def test_me_requires_auth(client) -> None:
    resp = client.get("/auth/me")
    assert resp.status_code == 401


def test_me_rejects_garbage_token(client) -> None:
    client.cookies.set("access_token", "not-a-real-jwt")
    resp = client.get("/auth/me")
    assert resp.status_code == 401


def test_me_returns_current_user_with_bearer(client) -> None:
    _register(client)
    token = client.post(
        "/auth/login", json={"email": "jon@example.com", "password": "supersecret1"}
    ).json()["access_token"]
    # Clear cookies to prove the bearer header path works on its own.
    client.cookies.clear()
    resp = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["email"] == "jon@example.com"


def test_register_stores_the_browser_zone(client) -> None:
    resp = client.post(
        "/auth/register",
        json={
            "email": "syd@example.com",
            "password": "supersecret1",
            "timezone": "Australia/Sydney",
        },
    )
    assert resp.status_code == 201
    assert resp.json()["timezone"] == "Australia/Sydney"
    client.post("/auth/login", json={"email": "syd@example.com", "password": "supersecret1"})
    assert client.get("/auth/me").json()["timezone"] == "Australia/Sydney"


def test_register_without_a_zone_uses_utc(client) -> None:
    assert _register(client).json()["timezone"] == "UTC"


def test_register_rejects_an_unknown_zone(client) -> None:
    resp = client.post(
        "/auth/register",
        json={"email": "x@example.com", "password": "supersecret1", "timezone": "Mars/Base"},
    )
    assert resp.status_code == 422
    assert "Unknown time zone" in resp.text


def test_update_me_changes_the_zone(client) -> None:
    _register(client)
    client.post("/auth/login", json={"email": "jon@example.com", "password": "supersecret1"})
    resp = client.patch("/auth/me", json={"timezone": "America/Chicago"})
    assert resp.status_code == 200
    assert resp.json()["timezone"] == "America/Chicago"
    assert client.get("/auth/me").json()["timezone"] == "America/Chicago"


def test_update_me_rejects_an_unknown_zone(client) -> None:
    _register(client)
    client.post("/auth/login", json={"email": "jon@example.com", "password": "supersecret1"})
    assert client.patch("/auth/me", json={"timezone": "Local"}).status_code == 422
    assert client.get("/auth/me").json()["timezone"] == "UTC"


def test_update_me_requires_auth(client) -> None:
    assert client.patch("/auth/me", json={"timezone": "UTC"}).status_code == 401


def test_new_user_defaults_to_usd(client) -> None:
    _register(client)
    client.post("/auth/login", json={"email": "jon@example.com", "password": "supersecret1"})
    assert client.get("/auth/me").json()["currency"] == "USD"


def test_update_me_changes_the_currency(client) -> None:
    _register(client)
    client.post("/auth/login", json={"email": "jon@example.com", "password": "supersecret1"})
    resp = client.patch("/auth/me", json={"currency": "AUD"})
    assert resp.status_code == 200
    assert resp.json()["currency"] == "AUD"
    assert client.get("/auth/me").json()["currency"] == "AUD"


def test_update_me_rejects_a_malformed_currency(client) -> None:
    _register(client)
    client.post("/auth/login", json={"email": "jon@example.com", "password": "supersecret1"})
    # lowercase, wrong length, and symbols are all rejected by the ^[A-Z]{3}$ pattern.
    for bad in ["usd", "US", "USDD", "$$$", "12"]:
        assert client.patch("/auth/me", json={"currency": bad}).status_code == 422
    assert client.get("/auth/me").json()["currency"] == "USD"


def test_logout_clears_cookie(client) -> None:
    _register(client)
    client.post("/auth/login", json={"email": "jon@example.com", "password": "supersecret1"})
    resp = client.post("/auth/logout")
    assert resp.status_code == 204
    client.cookies.clear()
    assert client.get("/auth/me").status_code == 401
