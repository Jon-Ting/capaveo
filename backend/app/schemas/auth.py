"""Auth request/response schemas."""

import uuid

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.schemas.timezone import TimeZoneName


class RegisterRequest(BaseModel):
    email: EmailStr
    # bcrypt hashes at most 72 bytes; cap here so we never truncate silently.
    password: str = Field(min_length=8, max_length=72)
    # The browser's zone, sent by the sign-up form; UTC when omitted.
    timezone: TimeZoneName | None = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=72)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    timezone: str


class UserUpdate(BaseModel):
    """Settings the user can change on their own account."""

    timezone: TimeZoneName


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
