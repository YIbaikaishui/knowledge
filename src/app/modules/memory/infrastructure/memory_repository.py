"""SQLAlchemy adapter for the memory repository port."""

from __future__ import annotations

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.memory.domain.model import MemoryItem
from app.modules.memory.domain.repository import MemoryMatch
from app.modules.query.domain.keyword import extract_keyword_terms
from app.modules.query.infrastructure.keyword_sql import keyword_score_expression


def _match_from_orm(memory: MemoryItem, score: float) -> MemoryMatch:
    return MemoryMatch(
        id=memory.id,
        scope=memory.scope,
        layer=memory.layer,
        title=memory.title,
        content=memory.content,
        tags=memory.tags,
        source_ref=memory.source_ref,
        created_at=memory.created_at,
        updated_at=memory.updated_at,
        score=score,
    )


class SqlMemoryRepository:
    """Implements :class:`app.modules.memory.domain.repository.MemoryRepository`."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, memory: MemoryItem) -> MemoryItem:
        self._session.add(memory)
        await self._session.commit()
        await self._session.refresh(memory)
        return memory

    async def get_for_user(self, user_id: int, memory_id: int) -> MemoryItem | None:
        statement = select(MemoryItem).where(
            MemoryItem.id == memory_id, MemoryItem.user_id == user_id
        )
        return await self._session.scalar(statement)

    async def list_for_user(
        self,
        user_id: int,
        *,
        scope: str | None = None,
        layer: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[MemoryItem]:
        statement = select(MemoryItem).where(MemoryItem.user_id == user_id)
        if scope is not None:
            statement = statement.where(MemoryItem.scope == scope)
        if layer is not None:
            statement = statement.where(MemoryItem.layer == layer)
        statement = statement.order_by(MemoryItem.updated_at.desc(), MemoryItem.id.desc())
        if limit is not None:
            statement = statement.limit(limit)
        if offset:
            statement = statement.offset(offset)
        result = await self._session.scalars(statement)
        return list(result)

    async def save(self, memory: MemoryItem) -> MemoryItem:
        self._session.add(memory)
        await self._session.commit()
        await self._session.refresh(memory)
        return memory

    async def delete(self, memory: MemoryItem) -> None:
        await self._session.delete(memory)
        await self._session.commit()

    async def vector_search(
        self,
        user_id: int,
        vector: list[float],
        top_k: int,
        *,
        scope: str | None = None,
        layer: str | None = None,
    ) -> list[MemoryMatch]:
        """Vector path: pgvector cosine distance (``<=>``), best first."""
        if top_k <= 0:
            return []
        # Only fixed clause literals are interpolated; every value is a bound parameter.
        clauses = ["user_id = :user_id"]
        params: dict[str, object] = {"q": vector, "user_id": user_id, "top_k": top_k}
        if scope is not None:
            clauses.append("scope = :scope")
            params["scope"] = scope
        if layer is not None:
            clauses.append("layer = :layer")
            params["layer"] = layer
        where_sql = " AND ".join(clauses)
        result = await self._session.execute(
            text(
                f"""
                SELECT id, scope, layer, title, content, tags, source_ref,
                       created_at, updated_at,
                       1 - (embedding <=> CAST(:q AS vector)) AS score
                FROM memories
                WHERE {where_sql}
                ORDER BY embedding <=> CAST(:q AS vector)
                LIMIT :top_k
                """
            ),
            params,
        )
        return [
            MemoryMatch(
                id=row.id,
                scope=row.scope,
                layer=row.layer,
                title=row.title,
                content=row.content,
                tags=row.tags,
                source_ref=row.source_ref,
                created_at=row.created_at,
                updated_at=row.updated_at,
                score=float(row.score),
            )
            for row in result
        ]

    async def keyword_search(
        self,
        user_id: int,
        query: str,
        top_k: int,
        *,
        scope: str | None = None,
        layer: str | None = None,
    ) -> list[MemoryMatch]:
        """Keyword path: coverage + frequency score over title, content and tags."""
        terms = extract_keyword_terms(query)
        if not terms or top_k <= 0:
            return []
        haystack = func.concat_ws(" ", MemoryItem.title, MemoryItem.content, MemoryItem.tags)
        any_hit, score_expr, total_occurrences = keyword_score_expression(haystack, terms)
        statement = select(MemoryItem, score_expr.label("score")).where(
            MemoryItem.user_id == user_id, any_hit
        )
        if scope is not None:
            statement = statement.where(MemoryItem.scope == scope)
        if layer is not None:
            statement = statement.where(MemoryItem.layer == layer)
        statement = statement.order_by(
            score_expr.desc(), total_occurrences.desc(), MemoryItem.id.asc()
        ).limit(top_k)
        result = await self._session.execute(statement)
        return [_match_from_orm(memory, float(score)) for memory, score in result]

    async def stored_embedding_dimension(self) -> int | None:
        result = await self._session.execute(
            text(
                "SELECT atttypmod FROM pg_attribute "
                "WHERE attrelid = 'memories'::regclass AND attname = 'embedding' "
                "AND NOT attisdropped"
            )
        )
        dimension = result.scalar_one_or_none()
        if dimension is None or int(dimension) <= 0:
            return None
        return int(dimension)
