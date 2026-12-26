"""API key repository port interface."""

from typing import Protocol

from app.modules.api_key.domain.model import ApiKey


class ApiKeyRepository(Protocol):
    """Persistence contract for ``ApiKey`` entities."""

    async def add(self, api_key: ApiKey) -> ApiKey: ...

    async def get(self, key_id: int) -> ApiKey | None: ...

    async def get_active_by_hash(self, key_hash: str) -> ApiKey | None:
        """Return the non-revoked key with this digest, or ``None``."""
        ...

    async def list_active_by_user(self, user_id: int) -> list[ApiKey]:
        """Return the user's non-revoked keys, newest first."""
        ...

    async def touch_last_used(self, key_id: int) -> None:
        """Stamp ``last_used_at`` with the database clock."""
        ...

    async def revoke(self, api_key: ApiKey) -> None:
        """Soft-revoke the key by setting ``revoked_at``."""
        ...
