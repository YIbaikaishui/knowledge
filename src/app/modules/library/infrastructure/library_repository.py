"""SQLAlchemy adapter for the library repository port."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.library.domain.model import Library


class SqlLibraryRepository:
    """Implements :class:`app.modules.library.domain.repository.LibraryRepository`."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, library: Library) -> Library:
        self._session.add(library)
        await self._session.commit()
        await self._session.refresh(library)
        return library

    async def get(self, library_id: int) -> Library | None:
        return await self._session.get(Library, library_id)

    async def get_default(self, user_id: int) -> Library | None:
        return await self._session.scalar(
            select(Library).where(Library.user_id == user_id, Library.is_default.is_(True))
        )

    async def get_by_name(self, user_id: int, name: str) -> Library | None:
        return await self._session.scalar(
            select(Library).where(Library.user_id == user_id, Library.name == name)
        )

    async def list_by_user(self, user_id: int) -> list[Library]:
        result = await self._session.scalars(
            select(Library).where(Library.user_id == user_id).order_by(Library.id)
        )
        return list(result)

    async def delete(self, library: Library) -> None:
        await self._session.delete(library)
        await self._session.commit()
