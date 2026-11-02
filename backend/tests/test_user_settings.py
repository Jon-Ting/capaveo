"""User settings on /auth/me: the sustainable weekly energy target set, clear and exposed."""

from fastapi.testclient import TestClient


def test_me_exposes_sustainable_weekly_energy_as_null_by_default(auth_client: TestClient) -> None:
    """A fresh account has no sustainable target."""
    body = auth_client.get("/auth/me").json()
    assert body["sustainable_weekly_energy"] is None


def test_set_sustainable_weekly_energy(auth_client: TestClient) -> None:
    """A PATCH stores the target and /auth/me reflects it."""
    resp = auth_client.patch("/auth/me", json={"sustainable_weekly_energy": "12.5"})
    assert resp.status_code == 200
    assert float(resp.json()["sustainable_weekly_energy"]) == 12.5
    assert float(auth_client.get("/auth/me").json()["sustainable_weekly_energy"]) == 12.5


def test_clearing_sustainable_weekly_energy_with_null(auth_client: TestClient) -> None:
    """An explicit null clears the target back to "no target"."""
    auth_client.patch("/auth/me", json={"sustainable_weekly_energy": "8"})
    resp = auth_client.patch("/auth/me", json={"sustainable_weekly_energy": None})
    assert resp.status_code == 200
    assert resp.json()["sustainable_weekly_energy"] is None


def test_omitting_sustainable_weekly_energy_leaves_it_unchanged(auth_client: TestClient) -> None:
    """A PATCH that only changes the time zone keeps a previously set target."""
    auth_client.patch("/auth/me", json={"sustainable_weekly_energy": "6"})
    auth_client.patch("/auth/me", json={"timezone": "Australia/Sydney"})
    assert float(auth_client.get("/auth/me").json()["sustainable_weekly_energy"]) == 6.0


def test_negative_sustainable_weekly_energy_is_rejected(auth_client: TestClient) -> None:
    """The target is a non-negative drain ceiling."""
    assert (
        auth_client.patch("/auth/me", json={"sustainable_weekly_energy": "-1"}).status_code == 422
    )
