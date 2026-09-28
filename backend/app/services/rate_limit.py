"""In-process sliding-window rate limiter (stdlib only).

Guards abuse-prone endpoints (login, register, manual sync). This is per-instance
and best-effort: it does not coordinate across replicas. For a single-instance
deployment it meaningfully throttles brute-force and sync-hammering; a shared
store (e.g. Redis) is the upgrade path if the app scales horizontally.
"""

import threading
import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, Request, status

from app.auth.deps import get_current_user
from app.config import settings
from app.models.user import User


class SlidingWindowLimiter:
    """Allow up to `limit` hits per `window` seconds for a given key."""

    def __init__(self, limit: int, window_seconds: int) -> None:
        self._limit = limit
        self._window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        """Record a hit for `key`; return False when the window is already full."""
        if self._limit <= 0:
            return True  # disabled
        now = time.monotonic()
        floor = now - self._window
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] < floor:
                hits.popleft()
            if len(hits) >= self._limit:
                return False
            hits.append(now)
            return True

    def reset(self) -> None:
        """Clear all recorded hits (used by tests)."""
        with self._lock:
            self._hits.clear()


_auth_limiter = SlidingWindowLimiter(settings.auth_rate_limit, settings.auth_rate_window_seconds)
_sync_limiter = SlidingWindowLimiter(settings.sync_rate_limit, settings.sync_rate_window_seconds)


def _client_ip(request: Request) -> str:
    """Best-effort client IP for keying auth limits."""
    return request.client.host if request.client else "unknown"


def _too_many() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="Too many requests; please slow down.",
    )


def auth_rate_limit(request: Request) -> None:
    """FastAPI dependency: throttle unauthenticated auth attempts by client IP."""
    if not _auth_limiter.allow(f"auth:{_client_ip(request)}"):
        raise _too_many()


def sync_rate_limit(user: User = Depends(get_current_user)) -> None:
    """FastAPI dependency: throttle manual sync triggers per authenticated user."""
    if not _sync_limiter.allow(f"sync:{user.id}"):
        raise _too_many()
