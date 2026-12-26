"""SQLAlchemy adapter for the document repository port."""

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.document.domain.model import Chunk, Document
from app.modules.library.domain.model import Library


class SqlDocumentRepository:
    """Implements :class:`app.modules.document.domain.repository.DocumentRepository`."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, document: Document) -> Document:
        self._session.add(document)
        await self._session.commit()
        await self._session.refresh(document)
        return document

    async def get(self, document_id: int) -> Document | None:
        return await self._session.get(Document, document_id)

    async def list_by_library(
        self, library_id: int, *, limit: int | None = None, offset: int = 0
    ) -> list[Document]:
        statement = select(Document).where(Document.library_id == library_id).order_by(Document.id)
        if limit is not None:
            statement = statement.limit(limit)
        if offset:
            statement = statement.offset(offset)
        result = await self._session.scalars(statement)
        return list(result)

    async def list_by_user(self, user_id: int) -> list[Document]:
        result = await self._session.scalars(
            select(Document)
            .join(Library, Library.id == Document.library_id)
            .where(Library.user_id == user_id)
            .order_by(Document.id)
        )
        return list(result)

    async def list_synced_by_library(self, library_id: int) -> list[Document]:
        result = await self._session.scalars(
            select(Document)
            .where(Document.library_id == library_id, Document.source_path.is_not(None))
            .order_by(Document.id)
        )
        return list(result)

    async def delete(self, document: Document) -> None:
        await self._session.delete(document)
        await self._session.commit()

    async def list_chunks(self, document_id: int) -> list[Chunk]:
        result = await self._session.scalars(
            select(Chunk).where(Chunk.document_id == document_id).order_by(Chunk.ordinal, Chunk.id)
        )
        return list(result)

    async def save_chunks(self, chunks: list[Chunk]) -> None:
        self._session.add_all(chunks)
        await self._session.commit()

    async def replace_chunks(self, document: Document, chunks: list[Chunk]) -> None:
        self._session.add(document)
        await self._session.execute(delete(Chunk).where(Chunk.document_id == document.id))
        self._session.add_all(chunks)
        await self._session.commit()
        await self._session.refresh(document)

    async def apply_sync(
        self,
        *,
        added: list[Document],
        replaced: list[tuple[Document, list[Chunk]]],
        touched: list[Document],
        deleted: list[Document],
    ) -> None:
        for document, chunks in replaced:
            self._session.add(document)
            await self._session.execute(delete(Chunk).where(Chunk.document_id == document.id))
            self._session.add_all(chunks)
        for document in touched:
            self._session.add(document)
        for document in deleted:
            await self._session.delete(document)
        if added:
            self._session.add_all(added)
        await self._session.commit()

    async def stored_embedding_dimension(self) -> int | None:
        result = await self._session.execute(
            text(
                "SELECT atttypmod FROM pg_attribute "
                "WHERE attrelid = 'chunks'::regclass AND attname = 'embedding' "
                "AND NOT attisdropped"
            )
        )
        dimension = result.scalar_one_or_none()
        if dimension is None or int(dimension) <= 0:
            return None
        return int(dimension)
