"""Query application service: ranked retrieval from one owned library."""

from app.infrastructure.embeddings import EmbeddingError, embed_query
from app.modules.library.application.library_service import LibraryNotFound, LibraryService
from app.modules.library.domain.repository import LibraryRepository
from app.modules.query.application.schemas import QueryHit, QueryRequest, QueryResult
from app.modules.query.domain.repository import ChunkRepository


class QueryError(Exception):
    """Base exception for the query domain. Raise subclasses from the service."""


class QueryLibraryNotFound(QueryError):
    """Raised when the target library does not exist (or is not owned)."""


class QueryEmbedFailed(QueryError):
    """Raised when the query string cannot be embedded."""


class QueryService:
    """Application service for ranked retrieval. No LLM generation."""

    def __init__(self, chunks: ChunkRepository, libraries: LibraryService) -> None:
        self._chunks = chunks
        self._libraries = libraries

    @classmethod
    def from_repositories(
        cls,
        chunk_repository: ChunkRepository,
        library_repository: LibraryRepository,
    ) -> "QueryService":
        return cls(chunk_repository, LibraryService(library_repository))

    async def search(self, user_id: int, data: QueryRequest) -> QueryResult:
        try:
            if data.library_id is None:
                library = await self._libraries.get_or_create_default(user_id)
            else:
                library = await self._libraries.get_owned(user_id, data.library_id)
        except LibraryNotFound as exc:
            raise QueryLibraryNotFound() from exc
        try:
            vector = await embed_query(data.q.strip())
        except EmbeddingError as exc:
            raise QueryEmbedFailed(str(exc)) from exc
        rows = await self._chunks.search(library.id, vector, data.top_k)
        hits = [
            QueryHit(
                chunk_id=chunk_id,
                document_id=document_id,
                document_title=document_title,
                ordinal=ordinal,
                content=content,
                score=score,
            )
            for chunk_id, document_id, document_title, ordinal, content, score in rows
        ]
        return QueryResult(library_id=library.id, items=hits)
