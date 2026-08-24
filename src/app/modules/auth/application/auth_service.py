"""Auth application service: registration and token issuance."""

from app.core.security import create_access_token, verify_password
from app.modules.auth.application.schemas import LoginRequest, RegisterRequest, Token
from app.modules.user.application.schemas import UserCreate
from app.modules.user.application.user_service import UserEmailTaken, UserService


class AuthError(Exception):
    """Base exception for the auth domain. Raise subclasses from the service."""


class InvalidCredentials(AuthError):
    """Raised when the email/password combination is wrong."""


class EmailAlreadyRegistered(AuthError):
    """Raised when registering with an email that already exists."""


class AuthService:
    """Application service for registration and token issuance.

    Builds on ``UserService``; auth has no entity of its own. Keep this layer free
    of HTTP concerns.
    """

    def __init__(self, user_service: UserService) -> None:
        self._users = user_service

    async def register(self, data: RegisterRequest):
        try:
            return await self._users.create(UserCreate(email=data.email, password=data.password))
        except UserEmailTaken as exc:
            raise EmailAlreadyRegistered() from exc

    async def login(self, data: LoginRequest) -> Token:
        user = await self._users.get_by_email(data.email)
        if user is None or not verify_password(data.password, user.password_hash):
            raise InvalidCredentials()
        return Token(access_token=create_access_token(str(user.id)))
