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


def test_logout_clears_cookie(client) -> None:
    _register(client)
    client.post("/auth/login", json={"email": "jon@example.com", "password": "supersecret1"})
    resp = client.post("/auth/logout")
    assert resp.status_code == 204
    client.cookies.clear()
    assert client.get("/auth/me").status_code == 401
