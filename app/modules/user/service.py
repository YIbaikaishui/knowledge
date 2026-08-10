from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.modules.user.model import User
from app.modules.user.schemas import UserCreate, UserUpdate


class UserError(Exception):
    """Base exception for the user module. Raise subclasses from the service."""


class UserNotFound(UserError):
    """Raised when the requested user does not exist."""


class UserEmailTaken(UserError):
    """Raised when the email is already registered."""


class UserService:
    """Business logic layer for user.

    Keep this layer free of HTTP concerns; raise ``UserError`` subclasses
    and let the router map them to ``HTTPException``.
    """

    async def create(self, session: AsyncSession, data: UserCreate) -> User:
        existing = await session.scalar(select(User).where(User.email == data.email))
        if existing is not None:
            raise UserEmailTaken()
        user = User(email=data.email, password_hash=hash_password(data.password))
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user

    async def list(self, session: AsyncSession) -> list[User]:
        result = await session.scalars(select(User))
        return list(result)

    async def get(self, session: AsyncSession, item_id: int) -> User:
        user = await session.get(User, item_id)
        if user is None:
            raise UserNotFound()
        return user

    async def get_by_email(self, session: AsyncSession, email: str) -> User | None:
        return await session.scalar(select(User).where(User.email == email))

    async def update(self, session: AsyncSession, item_id: int, data: UserUpdate) -> User:
        user = await self.get(session, item_id)
        if data.email is not None and data.email != user.email:
            existing = await self.get_by_email(session, data.email)
            if existing is not None:
                raise UserEmailTaken()
            user.email = data.email
        if data.password is not None:
            user.password_hash = hash_password(data.password)
        if data.is_active is not None:
            user.is_active = data.is_active
        await session.commit()
        await session.refresh(user)
        return user

    async def delete(self, session: AsyncSession, item_id: int) -> None:
        user = await self.get(session, item_id)
        await session.delete(user)
        await session.commit()
