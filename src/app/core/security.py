"""Password hashing and JWT helpers (no ORM imports to avoid import cycles)."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

from app.core.config import settings

_password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    """Hash a plaintext password with the recommended algorithm (argon2)."""
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an argon2 hash."""
    return _password_hash.verify(password, password_hash)


def create_access_token(subject: str) -> str:
    """Issue a signed JWT access token with the configured TTL."""
    expire = datetime.now(UTC) + timedelta(minutes=settings.jwt_expire_minutes)
    payload = {"sub": subject, "exp": expire}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> str | None:
    """Decode a JWT, returning the ``sub`` claim or ``None`` if invalid/expired."""
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return None
    return payload.get("sub")


#: Every API key starts with this prefix so the auth dependency can tell keys from JWTs.
API_KEY_PREFIX = "kb_"
#: Number of leading characters stored as the displayable ``key_prefix``.
API_KEY_PREFIX_LENGTH = 8


def generate_api_key() -> str:
    """Create a high-entropy API key: ``kb_`` + 43 URL-safe random characters."""
    return f"{API_KEY_PREFIX}{secrets.token_urlsafe(32)}"


def hash_api_key(raw_key: str) -> str:
    """SHA-256 hex digest of an API key. Only this digest is ever stored."""
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
