"""SQLAlchemy adapter for the document repository port."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.document.domain.model import Document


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

    async def list_by_library(self, library_id: int) -> list[Document]:
        result = await self._session.scalars(
            select(Document).where(Document.library_id == library_id).order_by(Document.id)
        )
        return list(result)

    async def delete(self, document: Document) -> None:
        await self._session.delete(document)
        await self._session.commit()
