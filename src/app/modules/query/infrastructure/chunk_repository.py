"""SQLAlchemy adapter for vector search over ``Chunk`` rows."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class SqlChunkRepository:
    """Implements :class:`app.modules.query.domain.repository.ChunkRepository`."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def search(
        self, library_id: int, vector: list[float], top_k: int
    ) -> list[tuple[int, int, str, int, str, float]]:
        result = await self._session.execute(
            text(
                """
                SELECT c.id AS chunk_id,
                       c.document_id AS document_id,
                       d.title AS document_title,
                       c.ordinal AS ordinal,
                       c.content AS content,
                       1 - (c.embedding <=> CAST(:q AS vector)) AS score
                FROM chunks c
                JOIN documents d ON d.id = c.document_id
                WHERE c.library_id = :library_id
                ORDER BY c.embedding <=> CAST(:q AS vector)
                LIMIT :top_k
                """
            ),
            {"q": vector, "library_id": library_id, "top_k": top_k},
        )
        return [
            (
                row.chunk_id,
                row.document_id,
                row.document_title,
                row.ordinal,
                row.content,
                float(row.score),
            )
            for row in result
        ]
