"""Query repository port interface."""

from typing import Protocol


class ChunkRepository(Protocol):
    """Persistence contract for vector search over chunks."""

    async def search(
        self, library_id: int, vector: list[float], top_k: int
    ) -> list[tuple[int, int, str, int, str, float]]: ...
