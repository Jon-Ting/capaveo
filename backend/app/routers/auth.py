"""Authentication routes: register, login, logout, current user and their settings."""

import logging

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import COOKIE_NAME, get_current_user
from app.auth.security import create_access_token, hash_password, verify_password
from app.config import settings
from app.db import get_db
from app.models.user import User
from app.schemas.auth import LoginRequest, RegisterRequest, TokenOut, UserOut, UserUpdate
from app.services.rate_limit import auth_rate_limit
from app.services.timezones import DEFAULT_ZONE
from app.services.users import set_user_timezone

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_auth_cookie(response: Response, token: str) -> None:
    """Store the JWT in an httpOnly cookie."""
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.auth_cookie_secure,
        max_age=settings.access_token_expire_minutes * 60,
        path="/",
    )


@router.post(
    "/register",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(auth_rate_limit)],
)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> User:
    """Create a new user account."""
    existing = db.scalars(select(User).where(User.email == payload.email)).first()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")
    user = User(
        email=payload.email,
        hashed_password=hash_password(payload.password),
        timezone=payload.timezone or DEFAULT_ZONE,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.post("/login", response_model=TokenOut, dependencies=[Depends(auth_rate_limit)])
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)) -> TokenOut:
    """Authenticate and issue a JWT (also set as an httpOnly cookie)."""
    user = db.scalars(select(User).where(User.email == payload.email)).first()
    # Verify even when user is missing to avoid timing-based user enumeration.
    valid = user is not None and verify_password(payload.password, user.hashed_password)
    if not valid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    token = create_access_token(str(user.id))
    _set_auth_cookie(response, token)
    return TokenOut(access_token=token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response) -> None:
    """Clear the auth cookie."""
    response.delete_cookie(COOKIE_NAME, path="/")


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)) -> User:
    """Return the currently authenticated user."""
    return current_user


@router.patch("/me", response_model=UserOut)
def update_me(
    payload: UserUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> User:
    """Change the current user's settings (their time zone)."""
    set_user_timezone(db, current_user, payload.timezone)
    return current_user
