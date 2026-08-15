from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DocumentBase(BaseModel):
    """Shared Document fields."""

    title: str = Field(min_length=1, max_length=500)
    content: str = Field(min_length=1)


class DocumentCreate(DocumentBase):
    """Payload for ingesting a document. Omit library_id to use the default library."""

    library_id: int | None = None


class DocumentRead(DocumentBase):
    """Response schema. ``from_attributes`` lets FastAPI serialize ORM objects."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    library_id: int
    status: str
    error: str | None
    created_at: datetime
