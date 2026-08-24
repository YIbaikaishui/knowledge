"""Document repository port interface."""

from typing import Protocol

from app.modules.document.domain.model import Document


class DocumentRepository(Protocol):
    """Persistence contract for ``Document`` entities."""

    async def add(self, document: Document) -> Document: ...

    async def get(self, document_id: int) -> Document | None: ...

    async def list_by_library(self, library_id: int) -> list[Document]: ...

    async def delete(self, document: Document) -> None: ...
