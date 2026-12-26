"""User application service (use cases)."""

from app.core.security import hash_password
from app.modules.user.application.schemas import UserCreate, UserUpdate
from app.modules.user.domain.model import User
from app.modules.user.domain.repository import UserRepository


class UserError(Exception):
    """Base exception for the user domain. Raise subclasses from the service."""


class UserNotFound(UserError):
    """Raised when the requested user does not exist."""


class UserEmailTaken(UserError):
    """Raised when the email is already registered."""


class UserForbidden(UserError):
    """Raised when a user tries to read or modify another user's account."""


class UserService:
    """Application service for user use cases. Free of HTTP concerns."""

    def __init__(self, repository: UserRepository) -> None:
        self._users = repository

    async def create(self, data: UserCreate) -> User:
        if await self._users.get_by_email(data.email) is not None:
            raise UserEmailTaken()
        return await self._users.add(
            User(email=data.email, password_hash=hash_password(data.password))
        )

    async def list_for_user(self, actor_id: int) -> list[User]:
        """Return only the caller's own account; other users are never listed."""
        return [await self.get(actor_id)]

    async def get(self, item_id: int) -> User:
        user = await self._users.get(item_id)
        if user is None:
            raise UserNotFound()
        return user

    async def get_owned(self, actor_id: int, item_id: int) -> User:
        """Fetch ``item_id`` only when it belongs to ``actor_id``."""
        user = await self.get(item_id)
        if user.id != actor_id:
            raise UserForbidden()
        return user

    async def get_by_email(self, email: str) -> User | None:
        return await self._users.get_by_email(email)

    async def update(self, actor_id: int, item_id: int, data: UserUpdate) -> User:
        user = await self.get_owned(actor_id, item_id)
        if data.email is not None and data.email != user.email:
            if await self._users.get_by_email(data.email) is not None:
                raise UserEmailTaken()
            user.email = data.email
        if data.password is not None:
            user.password_hash = hash_password(data.password)
        if data.is_active is not None:
            user.is_active = data.is_active
        await self._users.add(user)
        return user

    async def delete(self, actor_id: int, item_id: int) -> None:
        user = await self.get_owned(actor_id, item_id)
        await self._users.delete(user)
