from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.embeddings import EmbeddingError, embed_query
from app.modules.library.service import LibraryNotFound, LibraryService
from app.modules.query.schemas import QueryHit, QueryRequest, QueryResult


class QueryError(Exception):
    """Base exception for the query module. Raise subclasses from the service."""


class QueryLibraryNotFound(QueryError):
    """Raised when the target library does not exist (or is not owned)."""


class QueryEmbedFailed(QueryError):
    """Raised when the query string cannot be embedded."""


class QueryService:
    """Retrieve ranked chunks from one owned library. No LLM generation."""

    async def search(self, session: AsyncSession, user_id: int, data: QueryRequest) -> QueryResult:
        libraries = LibraryService()
        try:
            if data.library_id is None:
                library = await libraries.get_or_create_default(session, user_id)
            else:
                library = await libraries.get_owned(session, user_id, data.library_id)
        except LibraryNotFound as exc:
            raise QueryLibraryNotFound() from exc
        try:
            vector = await embed_query(data.q.strip())
        except EmbeddingError as exc:
            raise QueryEmbedFailed(str(exc)) from exc
        hits = await self._search_pgvector(session, library.id, vector, data.top_k)
        return QueryResult(library_id=library.id, items=hits)

    async def _search_pgvector(
        self,
        session: AsyncSession,
        library_id: int,
        vector: list[float],
        top_k: int,
    ) -> list[QueryHit]:
        result = await session.execute(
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
            QueryHit(
                chunk_id=row.chunk_id,
                document_id=row.document_id,
                document_title=row.document_title,
                ordinal=row.ordinal,
                content=row.content,
                score=float(row.score),
            )
            for row in result
        ]
