"""Symmetric encryption for OAuth refresh tokens stored at rest (Fernet)."""

import logging

from cryptography.fernet import Fernet, InvalidToken

from app.config import settings

logger = logging.getLogger(__name__)

# Dev-only sentinel: an empty key means "not configured". Guarded at startup in
# non-dev environments (see main.check_production_secrets).
_DEV_UNSET_KEY = ""


class TokenCryptoError(Exception):
    """Raised when a token cannot be encrypted or decrypted."""


def _fernet() -> Fernet:
    """Build a Fernet from the configured key; raise if unusable."""
    key = settings.sync_token_encryption_key
    if key == _DEV_UNSET_KEY:
        raise TokenCryptoError("SYNC_TOKEN_ENCRYPTION_KEY is not configured")
    try:
        return Fernet(key.encode("utf-8"))
    except (ValueError, TypeError) as exc:
        # Never include the key value in the message.
        raise TokenCryptoError("SYNC_TOKEN_ENCRYPTION_KEY is not a valid Fernet key") from exc


def encrypt_token(plaintext: str) -> bytes:
    """Encrypt a token to ciphertext bytes for storage. Never logs the value."""
    return _fernet().encrypt(plaintext.encode("utf-8"))


def decrypt_token(ciphertext: bytes) -> str:
    """Decrypt stored ciphertext back to the token. Never logs the value."""
    try:
        return _fernet().decrypt(ciphertext).decode("utf-8")
    except InvalidToken as exc:
        raise TokenCryptoError("Stored token could not be decrypted") from exc
