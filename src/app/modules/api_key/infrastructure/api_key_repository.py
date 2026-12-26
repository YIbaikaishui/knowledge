"""SQLAlchemy adapter for the API key repository port."""

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.api_key.domain.model import ApiKey


class SqlApiKeyRepository:
    """Implements :class:`app.modules.api_key.domain.repository.ApiKeyRepository`."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, api_key: ApiKey) -> ApiKey:
        self._session.add(api_key)
        await self._session.commit()
        await self._session.refresh(api_key)
        return api_key

    async def get(self, key_id: int) -> ApiKey | None:
        return await self._session.get(ApiKey, key_id)

    async def get_active_by_hash(self, key_hash: str) -> ApiKey | None:
        return await self._session.scalar(
            select(ApiKey).where(ApiKey.key_hash == key_hash, ApiKey.revoked_at.is_(None))
        )

    async def list_active_by_user(self, user_id: int) -> list[ApiKey]:
        result = await self._session.scalars(
            select(ApiKey)
            .where(ApiKey.user_id == user_id, ApiKey.revoked_at.is_(None))
            .order_by(ApiKey.created_at.desc(), ApiKey.id.desc())
        )
        return list(result)

    async def touch_last_used(self, key_id: int) -> None:
        await self._session.execute(
            update(ApiKey).where(ApiKey.id == key_id).values(last_used_at=func.now())
        )
        await self._session.commit()

    async def revoke(self, api_key: ApiKey) -> None:
        await self._session.execute(
            update(ApiKey).where(ApiKey.id == api_key.id).values(revoked_at=func.now())
        )
        await self._session.commit()
