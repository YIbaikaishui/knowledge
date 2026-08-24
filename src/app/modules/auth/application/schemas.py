"""Auth DTOs."""

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    """Payload for registering a new account."""

    email: EmailStr
    password: str = Field(min_length=8)


class LoginRequest(BaseModel):
    """Payload for logging in with email/password."""

    email: EmailStr
    password: str


class Token(BaseModel):
    """JWT access token returned on successful login."""

    access_token: str
    token_type: str = "bearer"
