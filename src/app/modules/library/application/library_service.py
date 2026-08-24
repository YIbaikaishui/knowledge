"""Library application service (use cases)."""

from app.modules.library.application.schemas import LibraryCreate, LibraryUpdate
from app.modules.library.domain.model import Library
from app.modules.library.domain.repository import LibraryRepository

DEFAULT_LIBRARY_NAME = "Default"


class LibraryError(Exception):
    """Base exception for the library domain. Raise subclasses from the service."""


class LibraryNotFound(LibraryError):
    """Raised when the requested library does not exist (or is not owned)."""


class LibraryNameTaken(LibraryError):
    """Raised when the user already has a library with this name."""


class LibraryProtected(LibraryError):
    """Raised when the default library cannot be deleted."""


class LibraryService:
    """Application service for library use cases. Free of HTTP concerns."""

    def __init__(self, repository: LibraryRepository) -> None:
        self._libraries = repository

    async def get_or_create_default(self, user_id: int) -> Library:
        library = await self._libraries.get_default(user_id)
        if library is not None:
            return library
        return await self._libraries.add(
            Library(user_id=user_id, name=DEFAULT_LIBRARY_NAME, is_default=True)
        )

    async def create(self, user_id: int, data: LibraryCreate) -> Library:
        await self.get_or_create_default(user_id)
        if await self._libraries.get_by_name(user_id, data.name) is not None:
            raise LibraryNameTaken()
        return await self._libraries.add(Library(user_id=user_id, name=data.name, is_default=False))

    async def list(self, user_id: int) -> list[Library]:
        await self.get_or_create_default(user_id)
        return await self._libraries.list_by_user(user_id)

    async def get_owned(self, user_id: int, library_id: int) -> Library:
        library = await self._libraries.get(library_id)
        if library is None or library.user_id != user_id:
            raise LibraryNotFound()
        return library

    async def get(self, user_id: int, item_id: int) -> Library:
        return await self.get_owned(user_id, item_id)

    async def update(self, user_id: int, item_id: int, data: LibraryUpdate) -> Library:
        library = await self.get_owned(user_id, item_id)
        if data.name is not None and data.name != library.name:
            clash = await self._libraries.get_by_name(user_id, data.name)
            if clash is not None and clash.id != library.id:
                raise LibraryNameTaken()
            library.name = data.name
        return await self._libraries.add(library)

    async def delete(self, user_id: int, item_id: int) -> None:
        library = await self.get_owned(user_id, item_id)
        if library.is_default:
            raise LibraryProtected()
        await self._libraries.delete(library)
