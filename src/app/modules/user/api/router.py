"""User HTTP router.

Every ``/users`` endpoint is self-service only: the authenticated caller may read,
update or delete their own account and nothing else. Accounts are created through
the public ``POST /auth/register`` endpoint, so ``POST /users`` is disabled.
"""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database import SessionDep
from app.modules.user.api.deps import CurrentUser
from app.modules.user.application.schemas import UserRead, UserUpdate
from app.modules.user.application.user_service import (
    UserEmailTaken,
    UserForbidden,
    UserNotFound,
    UserService,
)
from app.modules.user.domain.model import User
from app.modules.user.infrastructure.user_repository import SqlUserRepository

router = APIRouter(prefix="/users", tags=["users"])


def _service(session: AsyncSession) -> UserService:
    return UserService(SqlUserRepository(session))


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def create_user(_: CurrentUser) -> User:
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Creating users here is disabled; use /auth/register",
    )


@router.get("", response_model=list[UserRead])
async def list_users(session: SessionDep, current_user: CurrentUser) -> list[User]:
    return await _service(session).list_for_user(current_user.id)


@router.get("/{user_id}", response_model=UserRead)
async def get_user(user_id: int, session: SessionDep, current_user: CurrentUser) -> User:
    try:
        return await _service(session).get_owned(current_user.id, user_id)
    except UserNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    except UserForbidden:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You can only access your own account"
        )


@router.patch("/{user_id}", response_model=UserRead)
async def update_user(
    user_id: int, data: UserUpdate, session: SessionDep, current_user: CurrentUser
) -> User:
    try:
        return await _service(session).update(current_user.id, user_id, data)
    except UserNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    except UserForbidden:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You can only modify your own account"
        )
    except UserEmailTaken:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(user_id: int, session: SessionDep, current_user: CurrentUser) -> None:
    try:
        await _service(session).delete(current_user.id, user_id)
    except UserNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    except UserForbidden:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You can only delete your own account"
        )
