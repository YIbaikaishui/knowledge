"""Document application service (ingest + retrieval)."""

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from app.core.config import settings
from app.infrastructure.chunking import split_text
from app.infrastructure.embeddings import (
    EmbeddingDimensionMismatch,
    EmbeddingError,
    embed_texts,
)
from app.modules.document.application.schemas import (
    MAX_SOURCE_PATH_LENGTH,
    ChunkPreview,
    DocumentCreate,
    DocumentSyncRequest,
    DocumentSyncResult,
    DocumentUpdate,
    ReindexResult,
    SyncResultItem,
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
# Incremental sync limits (one request is validated and committed as a whole).
MAX_SYNC_FILES = 200
MAX_SYNC_TOTAL_BYTES = 8 * 1024 * 1024
SYNC_EMBED_BATCH_SIZE = 128
_WINDOWS_DRIVE = re.compile(r"^[A-Za-z]:")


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


class DocumentInvalidSourcePath(DocumentError):
    """Raised when a sync ``source_path`` is absolute, escapes the root, or repeats."""


class DocumentSyncTooLarge(DocumentError):
    """Raised when a sync batch exceeds the per-file, file-count, or total size limit."""


def content_hash_for(content: str) -> str:
    """SHA-256 hex digest of the stripped content, as stored in ``documents.content``."""
    return hashlib.sha256(content.strip().encode("utf-8")).hexdigest()


def normalize_source_path(raw: str) -> str:
    """Normalize a sync path to a relative POSIX path, rejecting anything unsafe."""
    value = (raw or "").strip().replace("\\", "/")
    if not value or "\x00" in value:
        raise DocumentInvalidSourcePath("source_path must be a non-empty relative path")
    if value.startswith("/") or _WINDOWS_DRIVE.match(value):
        raise DocumentInvalidSourcePath(
            "source_path must be relative to the synced root (no leading '/', no drive letter)"
        )
    parts: list[str] = []
    for part in value.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            raise DocumentInvalidSourcePath("source_path must not contain '..' segments")
        parts.append(part)
    if not parts:
        raise DocumentInvalidSourcePath("source_path must be a non-empty relative path")
    normalized = "/".join(parts)
    if len(normalized) > MAX_SOURCE_PATH_LENGTH:
        raise DocumentInvalidSourcePath(
            f"source_path must be at most {MAX_SOURCE_PATH_LENGTH} characters"
        )
    return normalized


@dataclass
class _PlannedSyncFile:
    """Internal per-file sync decision; ``parts`` is set when the file needs embedding."""

    source_path: str
    title: str
    content: str
    content_hash: str
    action: str = "added"
    existing: Document | None = None
    document: Document | None = None
    parts: list[str] | None = field(default=None)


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
            content_hash=content_hash_for(content),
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

    async def sync(self, user_id: int, data: DocumentSyncRequest) -> DocumentSyncResult:
        """Incrementally sync repository files into one owned library.

        Files are matched by ``(library_id, source_path)`` and compared by the
        SHA-256 of their stripped content. Validation and every embedding call
        happen before the first write, and the whole batch commits in a single
        transaction, so a dimension mismatch or provider failure leaves stored
        documents untouched. ``dry_run`` returns the same plan without writing.
        """
        if len(data.files) > MAX_SYNC_FILES:
            raise DocumentSyncTooLarge(f"Batch exceeds the {MAX_SYNC_FILES}-file sync limit")
        library = await self._owned_library(user_id, data.library_id)

        planned: list[_PlannedSyncFile] = []
        seen_paths: set[str] = set()
        total_bytes = 0
        for item in data.files:
            source_path = normalize_source_path(item.source_path)
            if source_path in seen_paths:
                raise DocumentInvalidSourcePath(f"Duplicate source_path in batch: {source_path}")
            seen_paths.add(source_path)
            if "\x00" in item.content:
                raise DocumentInvalidText("File looks like binary data; sync plain UTF-8 text")
            content = item.content.strip()
            if not content:
                raise DocumentEmpty()
            size = len(content.encode("utf-8"))
            if size > MAX_UPLOAD_BYTES:
                raise DocumentSyncTooLarge("File exceeds the 2 MB sync limit")
            total_bytes += size
            if total_bytes > MAX_SYNC_TOTAL_BYTES:
                raise DocumentSyncTooLarge("Batch exceeds the 8 MB sync limit")
            title = (item.title or "").strip() or source_path
            planned.append(
                _PlannedSyncFile(
                    source_path=source_path,
                    title=title,
                    content=content,
                    content_hash=content_hash_for(content),
                )
            )

        # Paths that prune must never delete: everything in this request's files,
        # plus the caller's full-run manifest when files arrive in several batches.
        keep_paths: set[str] = set(seen_paths)
        if data.manifest is not None:
            for raw_path in data.manifest:
                keep_paths.add(normalize_source_path(raw_path))

        existing_docs = await self._documents.list_synced_by_library(library.id)
        existing_by_path = {
            doc.source_path: doc for doc in existing_docs if doc.source_path is not None
        }

        # Classify every file first and collect the chunk texts that need vectors.
        chunk_texts: list[str] = []
        slices: list[tuple[_PlannedSyncFile, int, int]] = []
        for entry in planned:
            current = existing_by_path.get(entry.source_path)
            entry.existing = current
            content_changed = current is None or current.content_hash != entry.content_hash
            if current is None:
                entry.action = "added"
            elif content_changed:
                entry.action = "updated"
            elif current.title != entry.title:
                entry.action = "updated"  # title-only edit: metadata only, no embedding
            else:
                entry.action = "skipped"
            if not content_changed:
                # Skipped or title-only: no re-chunking and zero embedding calls.
                continue
            parts = split_text(entry.content, settings.chunk_size, settings.chunk_overlap)
            if not parts:
                raise DocumentEmpty()
            entry.parts = parts
            start = len(chunk_texts)
            chunk_texts.extend(parts)
            slices.append((entry, start, len(chunk_texts)))

        vectors_by_path: dict[str, list[list[float]]] = {}
        if not data.dry_run and chunk_texts:
            vectors: list[list[float]] = []
            for start in range(0, len(chunk_texts), SYNC_EMBED_BATCH_SIZE):
                batch = chunk_texts[start : start + SYNC_EMBED_BATCH_SIZE]
                vectors.extend(await self._embed(batch))
            if len(vectors) != len(chunk_texts):
                raise DocumentEmbedFailed("embedding provider returned the wrong number of vectors")
            for entry, start, end in slices:
                vectors_by_path[entry.source_path] = vectors[start:end]

        pruned_docs: list[Document] = []
        if data.prune:
            pruned_docs = sorted(
                (
                    doc
                    for doc in existing_docs
                    if doc.source_path is not None and doc.source_path not in keep_paths
                ),
                key=lambda doc: doc.source_path or "",
            )

        if not data.dry_run:
            added_docs: list[Document] = []
            replaced: list[tuple[Document, list[Chunk]]] = []
            touched: list[Document] = []
            for entry in planned:
                if entry.action == "added":
                    document = Document(
                        library_id=library.id,
                        title=entry.title,
                        content=entry.content,
                        status="ready",
                        source_path=entry.source_path,
                        content_hash=entry.content_hash,
                    )
                    entry.document = document
                    if entry.parts is not None:
                        document.chunks = [
                            Chunk(
                                library_id=library.id,
                                ordinal=index,
                                content=part,
                                embedding=vector,
                            )
                            for index, (part, vector) in enumerate(
                                zip(entry.parts, vectors_by_path[entry.source_path], strict=True)
                            )
                        ]
                    added_docs.append(document)
                elif entry.action == "updated":
                    document = entry.existing
                    assert document is not None
                    entry.document = document
                    document.title = entry.title
                    if entry.parts is not None:
                        document.content = entry.content
                        document.content_hash = entry.content_hash
                        document.status = "ready"
                        document.error = None
                        chunks = [
                            Chunk(
                                document_id=document.id,
                                library_id=document.library_id,
                                ordinal=index,
                                content=part,
                                embedding=vector,
                            )
                            for index, (part, vector) in enumerate(
                                zip(entry.parts, vectors_by_path[entry.source_path], strict=True)
                            )
                        ]
                        replaced.append((document, chunks))
                    else:
                        touched.append(document)
                else:
                    entry.document = entry.existing
            if added_docs or replaced or touched or pruned_docs:
                await self._documents.apply_sync(
                    added=added_docs,
                    replaced=replaced,
                    touched=touched,
                    deleted=pruned_docs,
                )
        else:
            for entry in planned:
                entry.document = entry.existing

        results: list[SyncResultItem] = []
        for entry in planned:
            document = entry.document
            results.append(
                SyncResultItem(
                    source_path=entry.source_path,
                    action=entry.action,
                    document_id=document.id if document is not None else None,
                    title=entry.title,
                    content_hash=entry.content_hash,
                )
            )
        for document in pruned_docs:
            results.append(
                SyncResultItem(
                    source_path=document.source_path or "",
                    action="pruned",
                    document_id=document.id,
                    title=document.title,
                    content_hash=document.content_hash,
                )
            )
        counts = {"added": 0, "updated": 0, "skipped": 0, "pruned": 0}
        for item in results:
            counts[item.action] += 1
        return DocumentSyncResult(
            library_id=library.id,
            dry_run=data.dry_run,
            added=counts["added"],
            updated=counts["updated"],
            skipped=counts["skipped"],
            pruned=counts["pruned"],
            results=results,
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
            document.content_hash = content_hash_for(new_content)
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
