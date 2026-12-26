"""Document DTOs."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_SOURCE_PATH_LENGTH = 500
MAX_SYNC_MANIFEST = 10000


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
    source_path: str | None = None
    content_hash: str | None = None
    created_at: datetime


class SyncFile(BaseModel):
    """One repository file submitted for incremental sync."""

    source_path: str = Field(min_length=1, max_length=MAX_SOURCE_PATH_LENGTH)
    title: str | None = Field(default=None, max_length=500)
    content: str


class DocumentSyncRequest(BaseModel):
    """Payload for ``POST /documents/sync``.

    ``manifest`` lets a client that uploads ``files`` in several batches state the
    complete list of source paths for the run; ``prune`` keeps every path in
    ``files`` plus ``manifest`` (default: only ``files``).
    """

    library_id: int | None = None
    files: list[SyncFile] = Field(default_factory=list)
    prune: bool = False
    dry_run: bool = False
    manifest: list[str] | None = Field(default=None, max_length=MAX_SYNC_MANIFEST)


class SyncResultItem(BaseModel):
    """Per-file outcome of a sync request (or of a dry-run plan)."""

    source_path: str
    action: Literal["added", "updated", "skipped", "pruned"]
    document_id: int | None
    title: str
    content_hash: str | None


class DocumentSyncResult(BaseModel):
    """Outcome of ``POST /documents/sync``: counts plus the per-file plan."""

    library_id: int
    dry_run: bool
    added: int
    updated: int
    skipped: int
    pruned: int
    results: list[SyncResultItem]


class ChunkPreview(BaseModel):
    """One chunk's text and size for previews; the embedding vector is never exposed."""

    chunk_index: int
    char_count: int
    content: str


class ReindexResult(BaseModel):
    """Outcome of a batch reindex over the chunks of the selected documents."""

    reindexed_documents: int
    reindexed_chunks: int
