from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.library.model import Library
from app.modules.library.schemas import LibraryCreate, LibraryUpdate

DEFAULT_LIBRARY_NAME = "Default"


class LibraryError(Exception):
    """Base exception for the library module. Raise subclasses from the service."""


class LibraryNotFound(LibraryError):
    """Raised when the requested library does not exist (or is not owned)."""


class LibraryNameTaken(LibraryError):
    """Raised when the user already has a library with this name."""


class LibraryProtected(LibraryError):
    """Raised when the default library cannot be deleted."""


class LibraryService:
    """Business logic layer for library.

    Keep this layer free of HTTP concerns; raise ``LibraryError`` subclasses
    and let the router map them to ``HTTPException``.
    """

    async def get_or_create_default(self, session: AsyncSession, user_id: int) -> Library:
        stmt = select(Library).where(Library.user_id == user_id, Library.is_default.is_(True))
        library = await session.scalar(stmt)
        if library is not None:
            return library
        library = Library(user_id=user_id, name=DEFAULT_LIBRARY_NAME, is_default=True)
        session.add(library)
        await session.commit()
        await session.refresh(library)
        return library

    async def create(self, session: AsyncSession, user_id: int, data: LibraryCreate) -> Library:
        await self.get_or_create_default(session, user_id)
        existing = await session.scalar(
            select(Library).where(Library.user_id == user_id, Library.name == data.name)
        )
        if existing is not None:
            raise LibraryNameTaken()
        library = Library(user_id=user_id, name=data.name, is_default=False)
        session.add(library)
        await session.commit()
        await session.refresh(library)
        return library

    async def list(self, session: AsyncSession, user_id: int) -> list[Library]:
        await self.get_or_create_default(session, user_id)
        result = await session.scalars(
            select(Library).where(Library.user_id == user_id).order_by(Library.id)
        )
        return list(result)

    async def get_owned(self, session: AsyncSession, user_id: int, library_id: int) -> Library:
        library = await session.get(Library, library_id)
        if library is None or library.user_id != user_id:
            raise LibraryNotFound()
        return library

    async def get(self, session: AsyncSession, user_id: int, item_id: int) -> Library:
        return await self.get_owned(session, user_id, item_id)

    async def update(
        self, session: AsyncSession, user_id: int, item_id: int, data: LibraryUpdate
    ) -> Library:
        library = await self.get_owned(session, user_id, item_id)
        if data.name is not None and data.name != library.name:
            clash = await session.scalar(
                select(Library).where(
                    Library.user_id == user_id,
                    Library.name == data.name,
                    Library.id != library.id,
                )
            )
            if clash is not None:
                raise LibraryNameTaken()
            library.name = data.name
        await session.commit()
        await session.refresh(library)
        return library

    async def delete(self, session: AsyncSession, user_id: int, item_id: int) -> None:
        library = await self.get_owned(session, user_id, item_id)
        if library.is_default:
            raise LibraryProtected()
        await session.delete(library)
        await session.commit()
