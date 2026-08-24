"""User repository port interface."""

from typing import Protocol

from app.modules.user.domain.model import User


class UserRepository(Protocol):
    """Persistence contract for ``User`` entities."""

    async def add(self, user: User) -> User: ...

    async def get(self, user_id: int) -> User | None: ...

    async def get_by_email(self, email: str) -> User | None: ...

    async def list(self) -> list[User]: ...

    async def delete(self, user: User) -> None: ...
