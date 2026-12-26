"""Query application service: ranked retrieval and optional grounded answering."""

from app.core.config import settings
from app.infrastructure.embeddings import EmbeddingError, embed_query
from app.infrastructure.llm import AnswerSource, LLMError, generate_answer
from app.modules.library.application.library_service import LibraryNotFound, LibraryService
from app.modules.library.domain.repository import LibraryRepository
from app.modules.query.application.fusion import (
    build_keyword_hits,
    build_vector_hits,
    fuse_hybrid_hits,
    rrf_candidate_k,
)
from app.modules.query.application.schemas import (
    AskCitation,
    AskRequest,
    AskResult,
    QueryHit,
    QueryRequest,
    QueryResult,
    RetrievalMode,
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
        self,
        user_id: int,
        q: str,
        library_id: int | None,
        top_k: int,
        mode: RetrievalMode,
    ) -> tuple[int, list[QueryHit]]:
        try:
            if library_id is None:
                library = await self._libraries.get_or_create_default(user_id)
            else:
                library = await self._libraries.get_owned(user_id, library_id)
        except LibraryNotFound as exc:
            raise QueryLibraryNotFound() from exc
        if mode == "keyword":
            # Lexical path needs no embedding call at all.
            rows = await self._chunks.keyword_search(library.id, q, top_k)
            return library.id, build_keyword_hits(rows)
        try:
            vector = await embed_query(q)
        except EmbeddingError as exc:
            raise QueryEmbedFailed(str(exc)) from exc
        if mode == "vector":
            rows = await self._chunks.search(library.id, vector, top_k)
            return library.id, build_vector_hits(rows)
        # Hybrid: both paths recall a deeper candidate pool, then RRF fuses the ranks.
        candidate_k = rrf_candidate_k(top_k)
        vector_rows = await self._chunks.search(library.id, vector, candidate_k)
        keyword_rows = await self._chunks.keyword_search(library.id, q, candidate_k)
        return library.id, fuse_hybrid_hits(vector_rows, keyword_rows, top_k)

    async def search(self, user_id: int, data: QueryRequest) -> QueryResult:
        library_id, hits = await self._retrieve(
            user_id, data.q, data.library_id, data.top_k, data.mode
        )
        return QueryResult(library_id=library_id, mode=data.mode, items=hits)

    async def ask(self, user_id: int, data: AskRequest) -> AskResult:
        """Retrieve top-k hits first; answer from them only when an LLM is configured."""
        library_id, hits = await self._retrieve(
            user_id, data.q, data.library_id, data.top_k, data.mode
        )
        if not hits:
            return AskResult(
                library_id=library_id,
                mode="retrieval_only",
                retrieval_mode=data.mode,
                answer=None,
                citations=[],
                hits=[],
                notice=NO_HITS_NOTICE,
            )
        if not settings.llm_configured:
            return AskResult(
                library_id=library_id,
                mode="retrieval_only",
                retrieval_mode=data.mode,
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
            retrieval_mode=data.mode,
            answer=answer,
            citations=citations,
            hits=hits,
            notice=None,
        )
