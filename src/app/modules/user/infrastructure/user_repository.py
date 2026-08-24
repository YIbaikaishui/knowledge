"""SQLAlchemy adapter for the user repository port."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.user.domain.model import User


class SqlUserRepository:
    """Implements :class:`app.modules.user.domain.repository.UserRepository`."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, user: User) -> User:
        self._session.add(user)
        await self._session.commit()
        await self._session.refresh(user)
        return user

    async def get(self, user_id: int) -> User | None:
        return await self._session.get(User, user_id)

    async def get_by_email(self, email: str) -> User | None:
        return await self._session.scalar(select(User).where(User.email == email))

    async def list(self) -> list[User]:
        result = await self._session.scalars(select(User))
        return list(result)

    async def delete(self, user: User) -> None:
        await self._session.delete(user)
        await self._session.commit()
