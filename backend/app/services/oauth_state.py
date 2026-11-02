"""Signed, short-lived OAuth `state` tokens binding a callback to its user.

The state is a JWT signed with the app's existing secret. It carries the user id
and a purpose claim, so a callback cannot be replayed for a different user or
reused as a general access token. This is the CSRF defense for the OAuth flow.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

from app.config import settings

_PURPOSE = "oauth_state"
_TTL_MINUTES = 10


class OAuthStateError(Exception):
    """Raised when an OAuth state token is missing, invalid, or expired."""


@dataclass(frozen=True)
class OAuthState:
    """The verified contents of an OAuth state token."""

    user_id: uuid.UUID
    push_existing: bool


def issue_state(user_id: uuid.UUID, provider: str, *, push_existing: bool = False) -> str:
    """Mint a signed state token bound to the user, provider and connect options."""
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "purpose": _PURPOSE,
        "provider": provider,
        "push_existing": bool(push_existing),
        "nonce": uuid.uuid4().hex,
        "exp": now + timedelta(minutes=_TTL_MINUTES),
        "iat": now,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def verify_state(state: str, provider: str) -> OAuthState:
    """Return the verified state (user id + connect options), else raise."""
    try:
        payload = jwt.decode(state, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError as exc:
        raise OAuthStateError("Invalid or expired OAuth state") from exc
    if payload.get("purpose") != _PURPOSE or payload.get("provider") != provider:
        raise OAuthStateError("OAuth state purpose/provider mismatch")
    try:
        user_id = uuid.UUID(payload["sub"])
    except (KeyError, ValueError) as exc:
        raise OAuthStateError("OAuth state missing a valid subject") from exc
    return OAuthState(user_id=user_id, push_existing=bool(payload.get("push_existing", False)))
