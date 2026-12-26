"""Document repository port interface."""

from typing import Protocol

from app.modules.document.domain.model import Chunk, Document


class DocumentRepository(Protocol):
    """Persistence contract for ``Document`` entities."""

    async def add(self, document: Document) -> Document: ...

    async def get(self, document_id: int) -> Document | None: ...

    async def list_by_library(
        self, library_id: int, *, limit: int | None = None, offset: int = 0
    ) -> list[Document]: ...

    async def list_by_user(self, user_id: int) -> list[Document]:
        """Every document in the libraries owned by ``user_id`` (unpaginated)."""
        ...

    async def list_synced_by_library(self, library_id: int) -> list[Document]:
        """Documents in ``library_id`` that carry a ``source_path`` (sync-managed only)."""
        ...

    async def delete(self, document: Document) -> None: ...

    async def list_chunks(self, document_id: int) -> list[Chunk]: ...

    async def save_chunks(self, chunks: list[Chunk]) -> None: ...

    async def replace_chunks(self, document: Document, chunks: list[Chunk]) -> None:
        """Persist pending document edits and swap in ``chunks`` as its only chunks."""
        ...

    async def apply_sync(
        self,
        *,
        added: list[Document],
        replaced: list[tuple[Document, list[Chunk]]],
        touched: list[Document],
        deleted: list[Document],
    ) -> None:
        """Persist one whole sync batch in a single transaction.

        ``added`` documents carry their chunks; ``replaced`` pairs have their old
        chunks swapped for the given ones; ``touched`` documents only changed
        metadata; ``deleted`` documents (pruned) are removed with their chunks.
        """
        ...

    async def stored_embedding_dimension(self) -> int | None:
        """Dimension of the persisted ``chunks.embedding`` column, if declared."""
        ...
