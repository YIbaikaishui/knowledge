"""API key application service."""

from app.core.security import (
    API_KEY_PREFIX,
    API_KEY_PREFIX_LENGTH,
    generate_api_key,
    hash_api_key,
)
from app.modules.api_key.application.schemas import ApiKeyCreate
from app.modules.api_key.domain.model import ApiKey
from app.modules.api_key.domain.repository import ApiKeyRepository


class ApiKeyError(Exception):
    """Base exception for the API key domain. Raise subclasses from the service."""


class ApiKeyNotFound(ApiKeyError):
    """Raised when the key does not exist or belongs to another user."""


class ApiKeyService:
    """Application service for issuing, listing, revoking and verifying API keys."""

    def __init__(self, repository: ApiKeyRepository) -> None:
        self._keys = repository

    async def create(self, user_id: int, data: ApiKeyCreate) -> tuple[ApiKey, str]:
        """Create a key and return ``(record, plaintext)``; the plaintext is never persisted."""
        plaintext = generate_api_key()
        api_key = ApiKey(
            user_id=user_id,
            name=data.name,
            key_prefix=plaintext[:API_KEY_PREFIX_LENGTH],
            key_hash=hash_api_key(plaintext),
        )
        return await self._keys.add(api_key), plaintext

    async def list(self, user_id: int) -> list[ApiKey]:
        return await self._keys.list_active_by_user(user_id)

    async def revoke(self, user_id: int, key_id: int) -> None:
        """Soft-revoke one of the caller's keys. Foreign or missing ids look the same."""
        api_key = await self._keys.get(key_id)
        if api_key is None or api_key.user_id != user_id:
            raise ApiKeyNotFound()
        if api_key.revoked_at is None:
            await self._keys.revoke(api_key)

    async def authenticate(self, raw_key: str) -> ApiKey | None:
        """Resolve a plaintext key to its active record and stamp ``last_used_at``.

        Returns ``None`` for malformed, unknown or revoked keys; revocation takes
        effect on the very next call because the database is consulted every time.
        """
        if not raw_key.startswith(API_KEY_PREFIX):
            return None
        api_key = await self._keys.get_active_by_hash(hash_api_key(raw_key))
        if api_key is None:
            return None
        await self._keys.touch_last_used(api_key.id)
        return api_key
