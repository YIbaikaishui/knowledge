from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.embeddings import EmbeddingError, embed_texts
from app.modules.document.chunking import split_text
from app.modules.document.model import Chunk, Document
from app.modules.document.schemas import DocumentCreate
from app.modules.library.model import Library
from app.modules.library.service import LibraryNotFound, LibraryService


class DocumentError(Exception):
    """Base exception for the document module. Raise subclasses from the service."""


class DocumentNotFound(DocumentError):
    """Raised when the requested document does not exist (or is not owned)."""


class DocumentEmpty(DocumentError):
    """Raised when content is empty after stripping."""


class DocumentEmbedFailed(DocumentError):
    """Raised when embedding fails during ingest."""


class DocumentService:
    """Business logic layer for document ingest.

    Keep this layer free of HTTP concerns; raise ``DocumentError`` subclasses
    and let the router map them to ``HTTPException``.
    """

    async def _owned_library(
        self, session: AsyncSession, user_id: int, library_id: int | None
    ) -> Library:
        libraries = LibraryService()
        if library_id is None:
            return await libraries.get_or_create_default(session, user_id)
        try:
            return await libraries.get_owned(session, user_id, library_id)
        except LibraryNotFound as exc:
            raise DocumentNotFound() from exc

    async def create(self, session: AsyncSession, user_id: int, data: DocumentCreate) -> Document:
        content = data.content.strip()
        if not content:
            raise DocumentEmpty()
        library = await self._owned_library(session, user_id, data.library_id)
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
        session.add(document)
        await session.commit()
        await session.refresh(document)
        return document

    async def list(
        self, session: AsyncSession, user_id: int, library_id: int | None = None
    ) -> list[Document]:
        library = await self._owned_library(session, user_id, library_id)
        result = await session.scalars(
            select(Document).where(Document.library_id == library.id).order_by(Document.id)
        )
        return list(result)

    async def get(self, session: AsyncSession, user_id: int, item_id: int) -> Document:
        document = await session.get(Document, item_id)
        if document is None:
            raise DocumentNotFound()
        try:
            await LibraryService().get_owned(session, user_id, document.library_id)
        except LibraryNotFound as exc:
            raise DocumentNotFound() from exc
        return document

    async def delete(self, session: AsyncSession, user_id: int, item_id: int) -> None:
        document = await self.get(session, user_id, item_id)
        await session.delete(document)
        await session.commit()
