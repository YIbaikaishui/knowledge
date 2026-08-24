"""User HTTP router."""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database import SessionDep
from app.modules.user.api.deps import CurrentUser
from app.modules.user.application.schemas import UserCreate, UserRead, UserUpdate
from app.modules.user.application.user_service import (
    UserEmailTaken,
    UserError,
    UserNotFound,
    UserService,
)
from app.modules.user.domain.model import User
from app.modules.user.infrastructure.user_repository import SqlUserRepository

router = APIRouter(prefix="/users", tags=["users"])


def _service(session: AsyncSession) -> UserService:
    return UserService(SqlUserRepository(session))


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def create_user(data: UserCreate, session: SessionDep, _: CurrentUser) -> User:
    try:
        return await _service(session).create(data)
    except UserEmailTaken:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")


@router.get("", response_model=list[UserRead])
async def list_users(session: SessionDep, _: CurrentUser) -> list[User]:
    return await _service(session).list()


@router.get("/{user_id}", response_model=UserRead)
async def get_user(user_id: int, session: SessionDep, _: CurrentUser) -> User:
    try:
        return await _service(session).get(user_id)
    except UserNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")


@router.patch("/{user_id}", response_model=UserRead)
async def update_user(user_id: int, data: UserUpdate, session: SessionDep, _: CurrentUser) -> User:
    try:
        return await _service(session).update(user_id, data)
    except UserNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    except UserEmailTaken:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(user_id: int, session: SessionDep, _: CurrentUser) -> None:
    try:
        await _service(session).delete(user_id)
    except UserError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
