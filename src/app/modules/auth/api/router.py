"""Auth HTTP router."""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database import SessionDep
from app.modules.auth.application.auth_service import (
    AuthError,
    AuthService,
    EmailAlreadyRegistered,
    InvalidCredentials,
)
from app.modules.auth.application.schemas import LoginRequest, RegisterRequest, Token
from app.modules.user.api.deps import CurrentUser
from app.modules.user.application.schemas import UserRead
from app.modules.user.application.user_service import UserService
from app.modules.user.domain.model import User
from app.modules.user.infrastructure.user_repository import SqlUserRepository

router = APIRouter(prefix="/auth", tags=["auth"])


def _service(session: AsyncSession) -> AuthService:
    return AuthService(UserService(SqlUserRepository(session)))


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def register(data: RegisterRequest, session: SessionDep) -> User:
    try:
        return await _service(session).register(data)
    except EmailAlreadyRegistered:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")
    except AuthError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/login", response_model=Token)
async def login(data: LoginRequest, session: SessionDep) -> Token:
    try:
        return await _service(session).login(data)
    except InvalidCredentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
        )


@router.get("/me", response_model=UserRead)
async def me(current_user: CurrentUser) -> User:
    return current_user
