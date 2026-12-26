"""Memory repository port interface."""

from datetime import datetime
from typing import NamedTuple, Protocol

from app.modules.memory.domain.model import MemoryItem


class MemoryMatch(NamedTuple):
    """One ranked memory returned by a retrieval path (vector or keyword)."""

    id: int
    scope: str
    layer: str
    title: str
    content: str
    tags: str
    source_ref: str | None
    created_at: datetime
    updated_at: datetime
    score: float


class MemoryRepository(Protocol):
    """Persistence contract for layered memories. Every read is scoped to ``user_id``."""

    async def add(self, memory: MemoryItem) -> MemoryItem:
        """Insert a memory and return it refreshed (ids and timestamps populated)."""
        ...

    async def get_for_user(self, user_id: int, memory_id: int) -> MemoryItem | None:
        """Return the memory only when it exists and belongs to ``user_id``."""
        ...

    async def list_for_user(
        self,
        user_id: int,
        *,
        scope: str | None = None,
        layer: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[MemoryItem]:
        """List the user's memories, most recently updated first."""
        ...

    async def save(self, memory: MemoryItem) -> MemoryItem:
        """Persist changes to an existing memory and return it refreshed."""
        ...

    async def delete(self, memory: MemoryItem) -> None:
        """Hard-delete a memory."""
        ...

    async def vector_search(
        self,
        user_id: int,
        vector: list[float],
        top_k: int,
        *,
        scope: str | None = None,
        layer: str | None = None,
    ) -> list[MemoryMatch]:
        """Vector path: pgvector cosine nearest neighbours of the user's memories."""
        ...

    async def keyword_search(
        self,
        user_id: int,
        query: str,
        top_k: int,
        *,
        scope: str | None = None,
        layer: str | None = None,
    ) -> list[MemoryMatch]:
        """Keyword path: lexical scoring over title + content + tags."""
        ...

    async def stored_embedding_dimension(self) -> int | None:
        """Dimension of the ``memories.embedding`` column (``None`` when unknown)."""
        ...
