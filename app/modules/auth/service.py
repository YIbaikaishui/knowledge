from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, verify_password
from app.modules.auth.schemas import LoginRequest, RegisterRequest, Token
from app.modules.user.model import User
from app.modules.user.schemas import UserCreate
from app.modules.user.service import UserEmailTaken, UserService


class AuthError(Exception):
    """Base exception for the auth module. Raise subclasses from the service."""


class InvalidCredentials(AuthError):
    """Raised when the email/password combination is wrong."""


class EmailAlreadyRegistered(AuthError):
    """Raised when registering with an email that already exists."""


class AuthService:
    """Business logic layer for auth: registration and token issuance.

    Builds on the ``UserService`` from the user module; auth has no entity
    of its own. Keep this layer free of HTTP concerns.
    """

    async def register(self, session: AsyncSession, data: RegisterRequest) -> User:
        try:
            return await UserService().create(
                session, UserCreate(email=data.email, password=data.password)
            )
        except UserEmailTaken as exc:
            raise EmailAlreadyRegistered() from exc

    async def login(self, session: AsyncSession, data: LoginRequest) -> Token:
        user = await UserService().get_by_email(session, data.email)
        if user is None or not verify_password(data.password, user.password_hash):
            raise InvalidCredentials()
        return Token(access_token=create_access_token(str(user.id)))
