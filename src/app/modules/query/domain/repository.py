"""Query repository port interface."""

from typing import NamedTuple, Protocol


class ChunkMatch(NamedTuple):
    """One ranked chunk returned by a retrieval path (vector or keyword)."""

    chunk_id: int
    document_id: int
    document_title: str
    ordinal: int
    content: str
    score: float


class ChunkRepository(Protocol):
    """Persistence contract for chunk retrieval."""

    async def search(self, library_id: int, vector: list[float], top_k: int) -> list[ChunkMatch]:
        """Vector path: pgvector cosine nearest neighbours, best first."""
        ...

    async def keyword_search(self, library_id: int, query: str, top_k: int) -> list[ChunkMatch]:
        """Keyword path: lexical scoring over chunk content, best first."""
        ...
