from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.modules.auth.schemas import LoginRequest, RegisterRequest, Token
from app.modules.auth.service import (
    AuthError,
    AuthService,
    EmailAlreadyRegistered,
    InvalidCredentials,
)
from app.modules.user.dependencies import CurrentUser
from app.modules.user.model import User
from app.modules.user.schemas import UserRead

SessionDep = Annotated[AsyncSession, Depends(get_session)]

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def register(data: RegisterRequest, session: SessionDep) -> User:
    try:
        return await AuthService().register(session, data)
    except EmailAlreadyRegistered:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")
    except AuthError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/login", response_model=Token)
async def login(data: LoginRequest, session: SessionDep) -> Token:
    try:
        return await AuthService().login(session, data)
    except InvalidCredentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
        )


@router.get("/me", response_model=UserRead)
async def me(current_user: CurrentUser) -> User:
    return current_user
