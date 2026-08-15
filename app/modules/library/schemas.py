from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class LibraryBase(BaseModel):
    """Shared Library fields."""

    name: str = Field(min_length=1, max_length=255)


class LibraryCreate(LibraryBase):
    """Payload for creating a library."""


class LibraryUpdate(BaseModel):
    """Payload for updating a library."""

    name: str | None = Field(default=None, min_length=1, max_length=255)


class LibraryRead(LibraryBase):
    """Response schema. ``from_attributes`` lets FastAPI serialize ORM objects."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    is_default: bool
    created_at: datetime
