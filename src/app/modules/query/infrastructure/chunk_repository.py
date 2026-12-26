"""SQLAlchemy adapters for vector and keyword search over ``Chunk`` rows."""

from __future__ import annotations

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.document.domain.model import Chunk, Document
from app.modules.query.domain.keyword import extract_keyword_terms
from app.modules.query.domain.repository import ChunkMatch
from app.modules.query.infrastructure.keyword_sql import keyword_score_expression


class SqlChunkRepository:
    """Implements :class:`app.modules.query.domain.repository.ChunkRepository`."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def search(self, library_id: int, vector: list[float], top_k: int) -> list[ChunkMatch]:
        """Vector path: pgvector cosine distance (``<=>``), best first."""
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
            ChunkMatch(
                row.chunk_id,
                row.document_id,
                row.document_title,
                row.ordinal,
                row.content,
                float(row.score),
            )
            for row in result
        ]

    async def keyword_search(self, library_id: int, query: str, top_k: int) -> list[ChunkMatch]:
        """Keyword path: coverage + frequency score over chunk content, best first."""
        terms = extract_keyword_terms(query)
        if not terms or top_k <= 0:
            return []
        any_hit, score_expr, total_occurrences = keyword_score_expression(Chunk.content, terms)
        statement = (
            select(
                Chunk.id.label("chunk_id"),
                Chunk.document_id.label("document_id"),
                Document.title.label("document_title"),
                Chunk.ordinal.label("ordinal"),
                Chunk.content.label("content"),
                score_expr.label("score"),
            )
            .join(Document, Document.id == Chunk.document_id)
            .where(Chunk.library_id == library_id, any_hit)
            .order_by(score_expr.desc(), total_occurrences.desc(), Chunk.id.asc())
            .limit(top_k)
        )
        result = await self._session.execute(statement)
        return [
            ChunkMatch(
                row.chunk_id,
                row.document_id,
                row.document_title,
                row.ordinal,
                row.content,
                float(row.score),
            )
            for row in result
        ]
