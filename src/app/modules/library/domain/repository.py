"""Library repository port interface."""

from typing import Protocol

from app.modules.library.domain.model import Library


class LibraryRepository(Protocol):
    """Persistence contract for ``Library`` entities."""

    async def add(self, library: Library) -> Library: ...

    async def get(self, library_id: int) -> Library | None: ...

    async def get_default(self, user_id: int) -> Library | None: ...

    async def get_by_name(self, user_id: int, name: str) -> Library | None: ...

    async def list_by_user(self, user_id: int) -> list[Library]: ...

    async def delete(self, library: Library) -> None: ...
