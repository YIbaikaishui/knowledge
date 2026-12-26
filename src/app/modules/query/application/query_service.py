"""Query application service: ranked retrieval and optional grounded answering."""

from app.core.config import settings
from app.infrastructure.embeddings import EmbeddingError, embed_query
from app.infrastructure.llm import AnswerSource, LLMError, generate_answer
from app.modules.library.application.library_service import LibraryNotFound, LibraryService
from app.modules.library.domain.repository import LibraryRepository
from app.modules.query.application.schemas import (
    AskCitation,
    AskRequest,
    AskResult,
    QueryHit,
    QueryRequest,
    QueryResult,
)
from app.modules.query.domain.repository import ChunkRepository

RETRIEVAL_ONLY_NO_LLM_NOTICE = "未配置 LLM（LLM_API_KEY），当前为纯检索模式，仅返回检索片段。"
NO_HITS_NOTICE = "未在知识库中检索到相关内容，无法生成回答。请换个说法或先补充文档。"


class QueryError(Exception):
    """Base exception for the query domain. Raise subclasses from the service."""


class QueryLibraryNotFound(QueryError):
    """Raised when the target library does not exist (or is not owned)."""


class QueryEmbedFailed(QueryError):
    """Raised when the query string cannot be embedded."""


class QueryLLMFailed(QueryError):
    """Raised when the configured LLM cannot produce an answer."""


class QueryService:
    """Application service for ranked retrieval plus optional LLM answers."""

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

    async def _retrieve(
        self, user_id: int, q: str, library_id: int | None, top_k: int
    ) -> tuple[int, list[QueryHit]]:
        try:
            if library_id is None:
                library = await self._libraries.get_or_create_default(user_id)
            else:
                library = await self._libraries.get_owned(user_id, library_id)
        except LibraryNotFound as exc:
            raise QueryLibraryNotFound() from exc
        try:
            vector = await embed_query(q)
        except EmbeddingError as exc:
            raise QueryEmbedFailed(str(exc)) from exc
        rows = await self._chunks.search(library.id, vector, top_k)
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
        return library.id, hits

    async def search(self, user_id: int, data: QueryRequest) -> QueryResult:
        library_id, hits = await self._retrieve(user_id, data.q, data.library_id, data.top_k)
        return QueryResult(library_id=library_id, items=hits)

    async def ask(self, user_id: int, data: AskRequest) -> AskResult:
        """Retrieve top-k hits first; answer from them only when an LLM is configured."""
        library_id, hits = await self._retrieve(user_id, data.q, data.library_id, data.top_k)
        if not hits:
            return AskResult(
                library_id=library_id,
                mode="retrieval_only",
                answer=None,
                citations=[],
                hits=[],
                notice=NO_HITS_NOTICE,
            )
        if not settings.llm_configured:
            return AskResult(
                library_id=library_id,
                mode="retrieval_only",
                answer=None,
                citations=[],
                hits=hits,
                notice=RETRIEVAL_ONLY_NO_LLM_NOTICE,
            )
        sources = [
            AnswerSource(
                ref=index + 1,
                title=hit.document_title,
                content=hit.content,
                chunk_index=hit.ordinal,
            )
            for index, hit in enumerate(hits)
        ]
        try:
            answer = await generate_answer(data.q, sources)
        except LLMError as exc:
            raise QueryLLMFailed(str(exc)) from exc
        citations = [
            AskCitation(
                ref=index + 1,
                document_id=hit.document_id,
                title=hit.document_title,
                chunk_index=hit.ordinal,
                score=hit.score,
            )
            for index, hit in enumerate(hits)
        ]
        return AskResult(
            library_id=library_id,
            mode="llm",
            answer=answer,
            citations=citations,
            hits=hits,
            notice=None,
        )
