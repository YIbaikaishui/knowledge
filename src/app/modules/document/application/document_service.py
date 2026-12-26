"""Document application service (ingest + retrieval)."""

from pathlib import PurePosixPath

from app.core.config import settings
from app.infrastructure.chunking import split_text
from app.infrastructure.embeddings import (
    EmbeddingDimensionMismatch,
    EmbeddingError,
    embed_texts,
)
from app.modules.document.application.schemas import (
    ChunkPreview,
    DocumentCreate,
    DocumentUpdate,
    ReindexResult,
)
from app.modules.document.domain.model import Chunk, Document
from app.modules.document.domain.repository import DocumentRepository
from app.modules.library.application.library_service import LibraryNotFound, LibraryService
from app.modules.library.domain.model import Library
from app.modules.library.domain.repository import LibraryRepository

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
ALLOWED_UPLOAD_EXTENSIONS = frozenset({".txt", ".md", ".markdown", ".json", ".csv"})
DEFAULT_LIST_LIMIT = 100
# Keep each provider request bounded when a batch reindex spans many chunks.
REINDEX_EMBED_BATCH_SIZE = 128


class DocumentError(Exception):
    """Base exception for the document domain. Raise subclasses from the service."""


class DocumentNotFound(DocumentError):
    """Raised when the requested document does not exist (or is not owned)."""


class DocumentEmpty(DocumentError):
    """Raised when content is empty after stripping."""


class DocumentEmbedFailed(DocumentError):
    """Raised when embedding fails during ingest or reindex."""


class DocumentDimensionMismatch(DocumentError):
    """Raised when embedding dimensions do not match the stored vector column."""


class DocumentUnsupportedFile(DocumentError):
    """Raised when an uploaded file has a missing or unsupported extension."""


class DocumentTooLarge(DocumentError):
    """Raised when an uploaded file exceeds ``MAX_UPLOAD_BYTES``."""


class DocumentInvalidText(DocumentError):
    """Raised when an uploaded file is binary or not decodable as UTF-8."""


class DocumentTitleTooLong(DocumentError):
    """Raised when an explicit upload title exceeds the column width."""


def _upload_basename(filename: str | None) -> str:
    """Strip any directory part (POSIX or Windows separators) from a client filename."""
    return (filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()


class DocumentService:
    """Application service for document ingest and retrieval. No HTTP concerns."""

    def __init__(self, repository: DocumentRepository, libraries: LibraryService) -> None:
        self._documents = repository
        self._libraries = libraries

    @classmethod
    def from_repositories(
        cls,
        repository: DocumentRepository,
        library_repository: LibraryRepository,
    ) -> "DocumentService":
        return cls(repository, LibraryService(library_repository))

    async def _owned_library(self, user_id: int, library_id: int | None) -> Library:
        if library_id is None:
            return await self._libraries.get_or_create_default(user_id)
        try:
            return await self._libraries.get_owned(user_id, library_id)
        except LibraryNotFound as exc:
            raise DocumentNotFound() from exc

    async def _embed(self, texts: list[str]) -> list[list[float]]:
        try:
            vectors = await embed_texts(texts)
        except EmbeddingDimensionMismatch as exc:
            raise DocumentDimensionMismatch(str(exc)) from exc
        except EmbeddingError as exc:
            raise DocumentEmbedFailed(str(exc)) from exc
        stored = await self._documents.stored_embedding_dimension()
        produced = len(vectors[0]) if vectors else 0
        if stored is not None and produced != stored:
            raise DocumentDimensionMismatch(
                f"embedding dimension {produced} does not match stored vector({stored}); "
                "rebuild the database schema and re-ingest documents"
            )
        return vectors

    async def create(self, user_id: int, data: DocumentCreate) -> Document:
        content = data.content.strip()
        if not content:
            raise DocumentEmpty()
        library = await self._owned_library(user_id, data.library_id)
        parts = split_text(content, settings.chunk_size, settings.chunk_overlap)
        if not parts:
            raise DocumentEmpty()
        vectors = await self._embed(parts)
        document = Document(
            library_id=library.id,
            title=data.title.strip(),
            content=content,
            status="ready",
        )
        document.chunks = [
            Chunk(
                library_id=library.id,
                ordinal=index,
                content=part,
                embedding=vector,
            )
            for index, (part, vector) in enumerate(zip(parts, vectors, strict=True))
        ]
        return await self._documents.add(document)

    async def create_from_upload(
        self,
        user_id: int,
        *,
        filename: str | None,
        raw: bytes,
        title: str | None = None,
        library_id: int | None = None,
    ) -> Document:
        """Ingest a UTF-8 plain-text upload. The title defaults to the filename stem."""
        base = _upload_basename(filename)
        path = PurePosixPath(base)
        if not base or path.suffix.lower() not in ALLOWED_UPLOAD_EXTENSIONS:
            allowed = ", ".join(sorted(ALLOWED_UPLOAD_EXTENSIONS))
            raise DocumentUnsupportedFile(f"Unsupported file type; allowed extensions: {allowed}")
        if len(raw) > MAX_UPLOAD_BYTES:
            limit_mb = MAX_UPLOAD_BYTES // (1024 * 1024)
            raise DocumentTooLarge(f"File exceeds the {limit_mb} MB upload limit")
        if b"\x00" in raw:
            raise DocumentInvalidText("File looks like binary data; upload plain UTF-8 text")
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise DocumentInvalidText("File is not valid UTF-8 text") from exc
        if not text.strip():
            raise DocumentEmpty()
        chosen_title = (title or "").strip() or (path.stem.strip() or base)
        if len(chosen_title) > 500:
            raise DocumentTitleTooLong("Title must be at most 500 characters")
        return await self.create(
            user_id,
            DocumentCreate(title=chosen_title, content=text, library_id=library_id),
        )

    async def update(self, user_id: int, item_id: int, data: DocumentUpdate) -> Document:
        """Edit title and/or content. A content change re-chunks and re-embeds the document."""
        document = await self.get(user_id, item_id)
        new_chunks: list[Chunk] | None = None
        new_content: str | None = None
        if data.content is not None:
            new_content = data.content.strip()
            if not new_content:
                raise DocumentEmpty()
            parts = split_text(new_content, settings.chunk_size, settings.chunk_overlap)
            if not parts:
                raise DocumentEmpty()
            vectors = await self._embed(parts)
            new_chunks = [
                Chunk(
                    document_id=document.id,
                    library_id=document.library_id,
                    ordinal=index,
                    content=part,
                    embedding=vector,
                )
                for index, (part, vector) in enumerate(zip(parts, vectors, strict=True))
            ]
        if data.title is not None:
            document.title = data.title.strip()
        if new_content is not None:
            document.content = new_content
        document.status = "ready"
        document.error = None
        if new_chunks is not None:
            await self._documents.replace_chunks(document, new_chunks)
        else:
            await self._documents.add(document)
        return document

    async def reindex(self, user_id: int, item_id: int) -> Document:
        """Recompute chunk embeddings for one owned document with the current provider."""
        document = await self.get(user_id, item_id)
        chunks = await self._documents.list_chunks(document.id)
        if not chunks:
            raise DocumentEmpty()
        vectors = await self._embed([chunk.content for chunk in chunks])
        for chunk, vector in zip(chunks, vectors, strict=True):
            chunk.embedding = vector
        await self._documents.save_chunks(chunks)
        return document

    async def reindex_all(self, user_id: int, library_id: int | None = None) -> ReindexResult:
        """Recompute chunk embeddings for one owned library, or every library the user owns.

        All vectors are produced before anything is written, so a provider or dimension
        failure leaves every stored embedding untouched.
        """
        if library_id is not None:
            library = await self._owned_library(user_id, library_id)
            documents = await self._documents.list_by_library(library.id)
        else:
            documents = await self._documents.list_by_user(user_id)
        chunks: list[Chunk] = []
        document_count = 0
        for document in documents:
            document_chunks = await self._documents.list_chunks(document.id)
            if not document_chunks:
                continue
            document_count += 1
            chunks.extend(document_chunks)
        if not chunks:
            return ReindexResult(reindexed_documents=0, reindexed_chunks=0)
        vectors: list[list[float]] = []
        for start in range(0, len(chunks), REINDEX_EMBED_BATCH_SIZE):
            batch = [chunk.content for chunk in chunks[start : start + REINDEX_EMBED_BATCH_SIZE]]
            vectors.extend(await self._embed(batch))
        for chunk, vector in zip(chunks, vectors, strict=True):
            chunk.embedding = vector
        await self._documents.save_chunks(chunks)
        return ReindexResult(reindexed_documents=document_count, reindexed_chunks=len(chunks))

    async def list_chunks(self, user_id: int, item_id: int) -> list[ChunkPreview]:
        """Chunk texts of one owned document, ordered by ordinal, without embedding vectors."""
        document = await self.get(user_id, item_id)
        chunks = await self._documents.list_chunks(document.id)
        return [
            ChunkPreview(
                chunk_index=chunk.ordinal,
                char_count=len(chunk.content),
                content=chunk.content,
            )
            for chunk in chunks
        ]

    async def list(
        self,
        user_id: int,
        library_id: int | None = None,
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[Document]:
        library = await self._owned_library(user_id, library_id)
        resolved_limit = DEFAULT_LIST_LIMIT if limit is None else limit
        return await self._documents.list_by_library(
            library.id, limit=resolved_limit, offset=offset
        )

    async def get(self, user_id: int, item_id: int) -> Document:
        document = await self._documents.get(item_id)
        if document is None:
            raise DocumentNotFound()
        try:
            await self._libraries.get_owned(user_id, document.library_id)
        except LibraryNotFound as exc:
            raise DocumentNotFound() from exc
        return document

    async def delete(self, user_id: int, item_id: int) -> None:
        document = await self.get(user_id, item_id)
        await self._documents.delete(document)
