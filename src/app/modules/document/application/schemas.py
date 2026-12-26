"""Document DTOs."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DocumentBase(BaseModel):
    """Shared Document fields."""

    title: str = Field(min_length=1, max_length=500)
    content: str = Field(min_length=1)


class DocumentCreate(DocumentBase):
    """Payload for ingesting a document. Omit library_id to use the default library."""

    library_id: int | None = None


class DocumentUpdate(BaseModel):
    """Payload for editing a document. Omitted fields stay unchanged."""

    title: str | None = Field(default=None, min_length=1, max_length=500)
    content: str | None = Field(default=None, min_length=1)

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("title must not be blank")
        return value


class DocumentRead(DocumentBase):
    """Response schema for a document."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    library_id: int
    status: str
    error: str | None
    created_at: datetime


class ChunkPreview(BaseModel):
    """One chunk's text and size for previews; the embedding vector is never exposed."""

    chunk_index: int
    char_count: int
    content: str


class ReindexResult(BaseModel):
    """Outcome of a batch reindex over the chunks of the selected documents."""

    reindexed_documents: int
    reindexed_chunks: int
