"""User DTOs."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserBase(BaseModel):
    """Shared User fields."""

    email: EmailStr


class UserCreate(UserBase):
    """Payload for creating a user."""

    password: str = Field(min_length=8)


class UserUpdate(BaseModel):
    """Payload for updating a user."""

    email: EmailStr | None = None
    password: str | None = Field(default=None, min_length=8)
    is_active: bool | None = None


class UserRead(UserBase):
    """Response schema. ``from_attributes`` lets FastAPI serialize ORM objects."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    is_active: bool
    created_at: datetime
