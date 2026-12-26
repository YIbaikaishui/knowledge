"""Memory application service: layered writes, edits and hybrid retrieval."""

from __future__ import annotations

from typing import cast

from app.infrastructure.embeddings import (
    EmbeddingDimensionMismatch,
    EmbeddingError,
    embed_texts,
)
from app.modules.memory.application.schemas import (
    DEFAULT_LIST_LIMIT,
    DEFAULT_SCOPE,
    MatchSource,
    MemoryCreate,
    MemoryHit,
    MemoryLayer,
    MemorySearchRequest,
    MemorySearchResult,
    MemoryUpdate,
    derive_title,
    normalize_source_ref,
    tags_from_text,
    tags_to_text,
    validate_tags,
)
from app.modules.memory.domain.model import MemoryItem
from app.modules.memory.domain.repository import MemoryMatch, MemoryRepository
from app.modules.query.application.fusion import RankedItem, fuse_rankings, rrf_candidate_k


class ChatMemoryError(Exception):
    """Base exception for the memory domain. Raise subclasses from the service."""


class MemoryNotFound(ChatMemoryError):
    """Raised when the memory does not exist or belongs to another user."""


class MemoryEmpty(ChatMemoryError):
    """Raised when memory content is empty after stripping."""


class MemoryEmbedFailed(ChatMemoryError):
    """Raised when the embedding provider fails during write or search."""


class MemoryDimensionMismatch(ChatMemoryError):
    """Raised when a new embedding does not match the stored vector column."""


def _clean_filter(value: str | None) -> str | None:
    """Optional scope filter: blank means "no filter"."""
    if value is None:
        return None
    return value.strip() or None


def _hit(
    match: MemoryMatch,
    *,
    score: float,
    rrf_score: float | None = None,
    vector_rank: int | None = None,
    keyword_rank: int | None = None,
    vector_score: float | None = None,
    keyword_score: float | None = None,
    matched_by: list[MatchSource] | None = None,
) -> MemoryHit:
    return MemoryHit(
        id=match.id,
        scope=match.scope,
        layer=cast(MemoryLayer, match.layer),
        title=match.title,
        content=match.content,
        tags=tags_from_text(match.tags),
        source_ref=match.source_ref,
        created_at=match.created_at,
        updated_at=match.updated_at,
        score=score,
        rrf_score=rrf_score,
        vector_rank=vector_rank,
        keyword_rank=keyword_rank,
        vector_score=vector_score,
        keyword_score=keyword_score,
        matched_by=matched_by or [],
    )


class MemoryService:
    """Application service for Chat Memory. No HTTP concerns."""

    def __init__(self, repository: MemoryRepository) -> None:
        self._memories = repository

    @classmethod
    def from_repository(cls, repository: MemoryRepository) -> MemoryService:
        return cls(repository)

    # ------------------------------------------------------------------ embedding

    async def _embed(self, content: str) -> list[float]:
        """Embed memory content for a write; dimension mismatch is a 409, failure a 502."""
        try:
            vectors = await embed_texts([content])
        except EmbeddingDimensionMismatch as exc:
            raise MemoryDimensionMismatch(str(exc)) from exc
        except EmbeddingError as exc:
            raise MemoryEmbedFailed(str(exc)) from exc
        if not vectors:
            raise MemoryEmbedFailed("embedding provider returned no vector")
        produced = len(vectors[0])
        stored = await self._memories.stored_embedding_dimension()
        if stored is not None and produced != stored:
            raise MemoryDimensionMismatch(
                f"embedding dimension {produced} does not match stored vector({stored}); "
                "rebuild the database schema and re-create memories"
            )
        return vectors[0]

    async def _embed_query(self, q: str) -> list[float]:
        """Embed a search query; any provider or dimension failure is a 502."""
        try:
            vectors = await embed_texts([q])
        except EmbeddingError as exc:
            raise MemoryEmbedFailed(str(exc)) from exc
        if not vectors:
            raise MemoryEmbedFailed("embedding provider returned no vector")
        produced = len(vectors[0])
        stored = await self._memories.stored_embedding_dimension()
        if stored is not None and produced != stored:
            raise MemoryEmbedFailed(
                f"embedding dimension {produced} does not match stored vector({stored}); "
                "rebuild the database schema and re-create memories"
            )
        return vectors[0]

    # ------------------------------------------------------------------ writes

    async def create(self, user_id: int, data: MemoryCreate) -> MemoryItem:
        content = data.content.strip()
        if not content:
            raise MemoryEmpty()
        title = data.title.strip() if data.title is not None else derive_title(content)
        embedding = await self._embed(content)
        memory = MemoryItem(
            user_id=user_id,
            scope=data.scope.strip() or DEFAULT_SCOPE,
            layer=data.layer,
            title=title,
            content=content,
            tags=tags_to_text(validate_tags(data.tags)),
            embedding=embedding,
            source_ref=normalize_source_ref(data.source_ref),
        )
        return await self._memories.add(memory)

    async def update(self, user_id: int, memory_id: int, data: MemoryUpdate) -> MemoryItem:
        """Edit a memory; the embedding is recomputed only when ``content`` changes."""
        memory = await self.get(user_id, memory_id)
        changed_content: str | None = None
        new_embedding: list[float] | None = None
        if data.content is not None:
            content = data.content.strip()
            if not content:
                raise MemoryEmpty()
            if content != memory.content:
                # Embed before touching the ORM object so failures leave it untouched.
                new_embedding = await self._embed(content)
                changed_content = content
        if changed_content is not None and new_embedding is not None:
            memory.content = changed_content
            memory.embedding = new_embedding
        if data.title is not None:
            memory.title = data.title.strip()
        if data.scope is not None:
            memory.scope = data.scope.strip()
        if data.layer is not None:
            memory.layer = data.layer
        if data.tags is not None:
            memory.tags = tags_to_text(validate_tags(data.tags))
        if "source_ref" in data.model_fields_set:
            memory.source_ref = normalize_source_ref(data.source_ref)
        return await self._memories.save(memory)

    async def delete(self, user_id: int, memory_id: int) -> None:
        memory = await self.get(user_id, memory_id)
        await self._memories.delete(memory)

    # ------------------------------------------------------------------ reads

    async def get(self, user_id: int, memory_id: int) -> MemoryItem:
        memory = await self._memories.get_for_user(user_id, memory_id)
        if memory is None:
            raise MemoryNotFound()
        return memory

    async def list(
        self,
        user_id: int,
        *,
        scope: str | None = None,
        layer: str | None = None,
        limit: int = DEFAULT_LIST_LIMIT,
        offset: int = 0,
    ) -> list[MemoryItem]:
        return await self._memories.list_for_user(
            user_id, scope=_clean_filter(scope), layer=layer, limit=limit, offset=offset
        )

    async def search(self, user_id: int, data: MemorySearchRequest) -> MemorySearchResult:
        """Ranked retrieval over the user's memories: hybrid (RRF) / vector / keyword."""
        scope = _clean_filter(data.scope)
        layer = data.layer
        if data.mode == "keyword":
            # Lexical path needs no embedding call at all.
            rows = await self._memories.keyword_search(
                user_id, data.q, top_k=data.top_k, scope=scope, layer=layer
            )
            return MemorySearchResult(
                mode="keyword",
                items=[
                    _hit(
                        match,
                        score=match.score,
                        keyword_rank=rank,
                        keyword_score=match.score,
                        matched_by=["keyword"],
                    )
                    for rank, match in enumerate(rows, start=1)
                ],
            )
        vector = await self._embed_query(data.q)
        if data.mode == "vector":
            rows = await self._memories.vector_search(
                user_id, vector, top_k=data.top_k, scope=scope, layer=layer
            )
            return MemorySearchResult(
                mode="vector",
                items=[
                    _hit(
                        match,
                        score=match.score,
                        vector_rank=rank,
                        vector_score=match.score,
                        matched_by=["vector"],
                    )
                    for rank, match in enumerate(rows, start=1)
                ],
            )
        # Hybrid: both paths recall a deeper candidate pool, then RRF fuses the ranks.
        candidate_k = rrf_candidate_k(data.top_k)
        vector_rows = await self._memories.vector_search(
            user_id, vector, top_k=candidate_k, scope=scope, layer=layer
        )
        keyword_rows = await self._memories.keyword_search(
            user_id, data.q, top_k=candidate_k, scope=scope, layer=layer
        )
        by_id: dict[int, MemoryMatch] = {}
        for match in keyword_rows:
            by_id[match.id] = match
        for match in vector_rows:
            by_id[match.id] = match
        ranks = fuse_rankings(
            [RankedItem(match.id, match.score) for match in vector_rows],
            [RankedItem(match.id, match.score) for match in keyword_rows],
            data.top_k,
        )
        return MemorySearchResult(
            mode="hybrid",
            items=[
                _hit(
                    by_id[rank.item_id],
                    score=rank.rrf_score,
                    rrf_score=rank.rrf_score,
                    vector_rank=rank.vector_rank,
                    keyword_rank=rank.keyword_rank,
                    vector_score=rank.vector_score,
                    keyword_score=rank.keyword_score,
                    matched_by=list(rank.matched_by),
                )
                for rank in ranks
            ],
        )
