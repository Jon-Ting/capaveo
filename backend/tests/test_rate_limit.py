"""Rate-limit unit + endpoint tests. The autouse fixture resets limiter state."""

from app.services.rate_limit import SlidingWindowLimiter, _auth_limiter


def test_sliding_window_allows_up_to_limit_then_blocks() -> None:
    limiter = SlidingWindowLimiter(limit=3, window_seconds=60)
    assert [limiter.allow("k") for _ in range(3)] == [True, True, True]
    assert limiter.allow("k") is False  # 4th within window is blocked


def test_sliding_window_keys_are_independent() -> None:
    limiter = SlidingWindowLimiter(limit=1, window_seconds=60)
    assert limiter.allow("a") is True
    assert limiter.allow("b") is True  # different key, own budget
    assert limiter.allow("a") is False


def test_zero_limit_disables() -> None:
    limiter = SlidingWindowLimiter(limit=0, window_seconds=60)
    assert all(limiter.allow("k") for _ in range(100))


def test_login_endpoint_returns_429_when_exhausted(client, monkeypatch) -> None:
    """Hammering login past the window returns 429, not another 401."""
    # Tighten the shared auth limiter for this test; the autouse fixture cleared it.
    monkeypatch.setattr(_auth_limiter, "_limit", 3)

    last = None
    for _ in range(5):
        last = client.post("/auth/login", json={"email": "nope@example.com", "password": "x"})
    assert last is not None
    assert last.status_code == 429
    assert "token" not in last.text.lower()
