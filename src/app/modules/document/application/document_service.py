"""Document application service (ingest + retrieval)."""

from app.core.config import settings
from app.infrastructure.chunking import split_text
from app.infrastructure.embeddings import EmbeddingError, embed_texts
from app.modules.document.application.schemas import DocumentCreate
from app.modules.document.domain.model import Chunk, Document
from app.modules.document.domain.repository import DocumentRepository
from app.modules.library.application.library_service import LibraryNotFound, LibraryService
from app.modules.library.domain.model import Library
from app.modules.library.domain.repository import LibraryRepository


class DocumentError(Exception):
    """Base exception for the document domain. Raise subclasses from the service."""


class DocumentNotFound(DocumentError):
    """Raised when the requested document does not exist (or is not owned)."""


class DocumentEmpty(DocumentError):
    """Raised when content is empty after stripping."""


class DocumentEmbedFailed(DocumentError):
    """Raised when embedding fails during ingest."""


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

    async def create(self, user_id: int, data: DocumentCreate) -> Document:
        content = data.content.strip()
        if not content:
            raise DocumentEmpty()
        library = await self._owned_library(user_id, data.library_id)
        parts = split_text(content, settings.chunk_size, settings.chunk_overlap)
        if not parts:
            raise DocumentEmpty()
        try:
            vectors = await embed_texts(parts)
        except EmbeddingError as exc:
            raise DocumentEmbedFailed(str(exc)) from exc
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

    async def list(self, user_id: int, library_id: int | None = None) -> list[Document]:
        library = await self._owned_library(user_id, library_id)
        return await self._documents.list_by_library(library.id)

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
