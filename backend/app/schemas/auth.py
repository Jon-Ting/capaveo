"""Auth request/response schemas."""

import uuid
from decimal import Decimal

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
    # ISO 4217 code money is displayed in.
    currency: str
    # Sustainable weekly energy target; null means none (forecast uses the recent average).
    sustainable_weekly_energy: Decimal | None = None


class UserUpdate(BaseModel):
    """Settings the user can change on their own account; each field is optional.

    `model_fields_set` tells a real `sustainable_weekly_energy: null` (clear the target)
    apart from the field being omitted (leave it unchanged).
    """

    timezone: TimeZoneName | None = None
    # A plausible 3-letter uppercase code; Intl.NumberFormat tolerates unknown codes
    # (it shows the code itself), so we don't validate against the full ISO 4217 list.
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    sustainable_weekly_energy: Decimal | None = Field(default=None, ge=0)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=72)
    # Same rule as register: bcrypt hashes at most 72 bytes, so cap there.
    new_password: str = Field(min_length=8, max_length=72)


class DeleteAccountRequest(BaseModel):
    """Re-auth for the destructive delete; the password gates the action."""

    password: str = Field(min_length=1, max_length=72)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
