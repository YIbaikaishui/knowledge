"""Reciprocal Rank Fusion (RRF) and result builders for the query application layer.

Pure functions only: no database or network access, so the fusion maths is unit
testable in isolation. ``fuse_rankings`` is the retrieval-agnostic core (ranked
ids + scores in, fused ranks out); ``fuse_hybrid_hits`` decorates chunks with it,
and memory search reuses the same core.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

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


@dataclass(frozen=True)
class RankedItem:
    """One ranked candidate from a single retrieval path (1-based position implied)."""

    item_id: int
    score: float


@dataclass
class FusedRank:
    """One item after RRF fusion, with per-path ranks, raw scores and provenance."""

    item_id: int
    rrf_score: float = 0.0
    vector_rank: int | None = None
    keyword_rank: int | None = None
    vector_score: float | None = None
    keyword_score: float | None = None
    matched_by: list[MatchSource] = field(default_factory=list)


def fuse_rankings(
    vector_items: Sequence[RankedItem],
    keyword_items: Sequence[RankedItem],
    top_k: int,
    *,
    k: int = RRF_K,
) -> list[FusedRank]:
    """Fuse vector and keyword rankings with RRF: ``sum(1 / (k + rank))`` over both paths.

    Ranks are 1-based and taken from list order. Ties are broken by the better
    single-path rank, then by ``item_id`` so the order is deterministic.
    """
    entries: dict[int, FusedRank] = {}
    for rank, item in enumerate(vector_items, start=1):
        entry = entries.setdefault(item.item_id, FusedRank(item_id=item.item_id))
        entry.vector_rank = rank
        entry.vector_score = item.score
    for rank, item in enumerate(keyword_items, start=1):
        entry = entries.setdefault(item.item_id, FusedRank(item_id=item.item_id))
        entry.keyword_rank = rank
        entry.keyword_score = item.score

    missing_rank = top_k + len(entries) + 1
    for entry in entries.values():
        if entry.vector_rank is not None:
            entry.rrf_score += 1.0 / (k + entry.vector_rank)
            entry.matched_by.append("vector")
        if entry.keyword_rank is not None:
            entry.rrf_score += 1.0 / (k + entry.keyword_rank)
            entry.matched_by.append("keyword")

    def _sort_key(entry: FusedRank) -> tuple[float, int, int]:
        best_rank = min(
            entry.vector_rank if entry.vector_rank is not None else missing_rank,
            entry.keyword_rank if entry.keyword_rank is not None else missing_rank,
        )
        return (-entry.rrf_score, best_rank, entry.item_id)

    return sorted(entries.values(), key=_sort_key)[:top_k]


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


def fuse_hybrid_hits(
    vector_matches: Sequence[ChunkMatch],
    keyword_matches: Sequence[ChunkMatch],
    top_k: int,
    *,
    k: int = RRF_K,
) -> list[QueryHit]:
    """Fuse chunk rankings: RRF over both paths, keeping chunk metadata for each hit."""
    matches: dict[int, ChunkMatch] = {}
    for match in vector_matches:
        matches.setdefault(match.chunk_id, match)
    for match in keyword_matches:
        matches.setdefault(match.chunk_id, match)
    ranks = fuse_rankings(
        [RankedItem(match.chunk_id, match.score) for match in vector_matches],
        [RankedItem(match.chunk_id, match.score) for match in keyword_matches],
        top_k,
        k=k,
    )
    hits: list[QueryHit] = []
    for rank in ranks:
        match = matches[rank.item_id]
        hits.append(
            QueryHit(
                chunk_id=match.chunk_id,
                document_id=match.document_id,
                document_title=match.document_title,
                ordinal=match.ordinal,
                content=match.content,
                score=rank.rrf_score,
                rrf_score=rank.rrf_score,
                vector_rank=rank.vector_rank,
                keyword_rank=rank.keyword_rank,
                vector_score=rank.vector_score,
                keyword_score=rank.keyword_score,
                matched_by=rank.matched_by,
            )
        )
    return hits
