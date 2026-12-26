"""Reciprocal Rank Fusion (RRF) and result builders for the query application layer.

Pure functions only: no database or network access, so the fusion maths is unit
testable in isolation.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.modules.query.application.schemas import MatchSource, QueryHit
from app.modules.query.domain.repository import ChunkMatch

#: RRF smoothing constant from Cormack et al. (2009).
RRF_K = 60
#: Hybrid candidate pool per path: ``min(max(top_k * MULTIPLIER, MIN), MAX)``.
HYBRID_CANDIDATE_MULTIPLIER = 4
HYBRID_MIN_CANDIDATES = 20
HYBRID_MAX_CANDIDATES = 100


def rrf_candidate_k(top_k: int) -> int:
    """How many candidates each retrieval path contributes to hybrid fusion."""
    return min(
        max(top_k * HYBRID_CANDIDATE_MULTIPLIER, HYBRID_MIN_CANDIDATES), HYBRID_MAX_CANDIDATES
    )


def build_vector_hits(matches: Sequence[ChunkMatch]) -> list[QueryHit]:
    """Shape vector-only results: cosine score, vector rank, ``matched_by=["vector"]``."""
    return [
        QueryHit(
            chunk_id=match.chunk_id,
            document_id=match.document_id,
            document_title=match.document_title,
            ordinal=match.ordinal,
            content=match.content,
            score=match.score,
            vector_rank=rank,
            vector_score=match.score,
            matched_by=["vector"],
        )
        for rank, match in enumerate(matches, start=1)
    ]


def build_keyword_hits(matches: Sequence[ChunkMatch]) -> list[QueryHit]:
    """Shape keyword-only results: keyword score, keyword rank, ``matched_by=["keyword"]``."""
    return [
        QueryHit(
            chunk_id=match.chunk_id,
            document_id=match.document_id,
            document_title=match.document_title,
            ordinal=match.ordinal,
            content=match.content,
            score=match.score,
            keyword_rank=rank,
            keyword_score=match.score,
            matched_by=["keyword"],
        )
        for rank, match in enumerate(matches, start=1)
    ]


@dataclass
class _FusedEntry:
    match: ChunkMatch
    vector_rank: int | None = None
    keyword_rank: int | None = None
    vector_score: float | None = None
    keyword_score: float | None = None


def fuse_hybrid_hits(
    vector_matches: Sequence[ChunkMatch],
    keyword_matches: Sequence[ChunkMatch],
    top_k: int,
    *,
    k: int = RRF_K,
) -> list[QueryHit]:
    """Fuse vector and keyword rankings with RRF: ``sum(1 / (k + rank))`` over both paths.

    Ranks are 1-based. Ties are broken by the better single-path rank, then by
    ``chunk_id`` so the order is deterministic.
    """
    entries: dict[int, _FusedEntry] = {}
    for rank, match in enumerate(vector_matches, start=1):
        entry = entries.setdefault(match.chunk_id, _FusedEntry(match=match))
        entry.vector_rank = rank
        entry.vector_score = match.score
    for rank, match in enumerate(keyword_matches, start=1):
        entry = entries.setdefault(match.chunk_id, _FusedEntry(match=match))
        entry.keyword_rank = rank
        entry.keyword_score = match.score

    fused: list[QueryHit] = []
    for entry in entries.values():
        rrf_score = 0.0
        matched_by: list[MatchSource] = []
        if entry.vector_rank is not None:
            rrf_score += 1.0 / (k + entry.vector_rank)
            matched_by.append("vector")
        if entry.keyword_rank is not None:
            rrf_score += 1.0 / (k + entry.keyword_rank)
            matched_by.append("keyword")
        fused.append(
            QueryHit(
                chunk_id=entry.match.chunk_id,
                document_id=entry.match.document_id,
                document_title=entry.match.document_title,
                ordinal=entry.match.ordinal,
                content=entry.match.content,
                score=rrf_score,
                rrf_score=rrf_score,
                vector_rank=entry.vector_rank,
                keyword_rank=entry.keyword_rank,
                vector_score=entry.vector_score,
                keyword_score=entry.keyword_score,
                matched_by=matched_by,
            )
        )

    def _sort_key(hit: QueryHit) -> tuple[float, int, int]:
        best_rank = min(
            hit.vector_rank if hit.vector_rank is not None else top_k + len(entries) + 1,
            hit.keyword_rank if hit.keyword_rank is not None else top_k + len(entries) + 1,
        )
        return (-(hit.rrf_score or 0.0), best_rank, hit.chunk_id)

    fused.sort(key=_sort_key)
    return fused[:top_k]
