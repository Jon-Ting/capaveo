"""Symmetric encryption for OAuth refresh tokens stored at rest (Fernet).

Supports key rotation: `sync_token_encryption_key` may be a comma-separated list
of Fernet keys. The first key encrypts new tokens; every key can decrypt. To
rotate, prepend a fresh key, redeploy, then drop the old key once tokens have
been re-encrypted (any write re-encrypts under the primary key). This avoids
orphaning stored tokens when the key changes.
"""

import logging

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.config import settings

logger = logging.getLogger(__name__)

# Dev-only sentinel: an empty key means "not configured". Guarded at startup in
# non-dev environments (see main.check_production_secrets).
_DEV_UNSET_KEY = ""


class TokenCryptoError(Exception):
    """Raised when a token cannot be encrypted or decrypted (e.g. wrong/rotated key)."""


def _keys() -> list[str]:
    """Parse the configured key(s): comma-separated, primary first, blanks dropped."""
    raw = settings.sync_token_encryption_key
    if raw == _DEV_UNSET_KEY:
        raise TokenCryptoError("SYNC_TOKEN_ENCRYPTION_KEY is not configured")
    return [k.strip() for k in raw.split(",") if k.strip()]


def _fernet() -> MultiFernet:
    """Build a MultiFernet from the configured key(s); raise if unusable."""
    keys = _keys()
    if not keys:
        raise TokenCryptoError("SYNC_TOKEN_ENCRYPTION_KEY is not configured")
    try:
        return MultiFernet([Fernet(k.encode("utf-8")) for k in keys])
    except (ValueError, TypeError) as exc:
        # Never include any key value in the message.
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
