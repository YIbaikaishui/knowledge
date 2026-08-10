from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.modules.user.dependencies import CurrentUser
from app.modules.user.model import User
from app.modules.user.schemas import UserCreate, UserRead, UserUpdate
from app.modules.user.service import UserEmailTaken, UserError, UserNotFound, UserService

SessionDep = Annotated[AsyncSession, Depends(get_session)]

router = APIRouter(prefix="/users", tags=["users"])


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def create_user(data: UserCreate, session: SessionDep, _: CurrentUser) -> User:
    try:
        return await UserService().create(session, data)
    except UserEmailTaken:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")


@router.get("", response_model=list[UserRead])
async def list_users(session: SessionDep, _: CurrentUser) -> list[User]:
    return await UserService().list(session)


@router.get("/{user_id}", response_model=UserRead)
async def get_user(user_id: int, session: SessionDep, _: CurrentUser) -> User:
    try:
        return await UserService().get(session, user_id)
    except UserNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")


@router.patch("/{user_id}", response_model=UserRead)
async def update_user(user_id: int, data: UserUpdate, session: SessionDep, _: CurrentUser) -> User:
    try:
        return await UserService().update(session, user_id, data)
    except UserNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    except UserEmailTaken:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(user_id: int, session: SessionDep, _: CurrentUser) -> None:
    try:
        await UserService().delete(session, user_id)
    except UserError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
