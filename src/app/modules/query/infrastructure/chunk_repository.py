"""SQLAlchemy adapters for vector and keyword search over ``Chunk`` rows."""

from __future__ import annotations

import operator
from functools import reduce

from sqlalchemy import Float, case, func, literal, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.modules.document.domain.model import Chunk, Document
from app.modules.query.domain.keyword import (
    KEYWORD_ASCII_SUBSTRING_CREDIT,
    KEYWORD_ASCII_WORD_CREDIT,
    KEYWORD_CJK_HIT_CREDIT,
    KEYWORD_COVERAGE_WEIGHT,
    KEYWORD_FREQUENCY_CAP,
    KEYWORD_FREQUENCY_WEIGHT,
    KeywordTerm,
    extract_keyword_terms,
)
from app.modules.query.domain.repository import ChunkMatch


def _keyword_expressions(
    terms: list[KeywordTerm],
) -> tuple[ColumnElement[bool], ColumnElement[float], ColumnElement[int]]:
    """Build parameterised SQL expressions for hit filter, credit sum and occurrence sum.

    Every term, regex pattern and weight is passed as a bound parameter; nothing is
    interpolated into SQL text. ``lower(content)`` is the haystack for both paths:
    ASCII terms use an explicit word-boundary regex (not adjacent to ``[a-z0-9_]``)
    for full credit and a ``strpos`` substring check for half credit; CJK terms use
    ``strpos`` only. The lookaround is locale-independent and treats CJK characters
    next to an identifier (``返回ERR_QUOTA_EXCEEDED，``) as word boundaries.
    """
    lower_content = func.lower(Chunk.content)
    hits: list[ColumnElement[bool]] = []
    credits: list[ColumnElement[float]] = []
    occurrences: list[ColumnElement[int]] = []
    for term in terms:
        value = term.text
        substring_hit = func.strpos(lower_content, value) > 0
        if term.kind == "ascii":
            # ``value`` only contains [a-z0-9_], so it needs no regex escaping.
            word_hit = lower_content.op("~")(literal(f"(?<![a-z0-9_]){value}(?![a-z0-9_])"))
            hit = or_(word_hit, substring_hit)
            credit = case(
                (word_hit, literal(KEYWORD_ASCII_WORD_CREDIT, Float)),
                (substring_hit, literal(KEYWORD_ASCII_SUBSTRING_CREDIT, Float)),
                else_=literal(0.0, Float),
            )
        else:
            hit = substring_hit
            credit = case(
                (substring_hit, literal(KEYWORD_CJK_HIT_CREDIT, Float)),
                else_=literal(0.0, Float),
            )
        replaced = func.replace(lower_content, value, literal(""))
        count = (func.length(lower_content) - func.length(replaced)) / literal(len(value))
        occurrence = case((substring_hit, count), else_=literal(0))
        hits.append(hit)
        credits.append(credit)
        occurrences.append(occurrence)
    any_hit = reduce(or_, hits)
    total_credit = reduce(operator.add, credits)
    total_occurrences = reduce(operator.add, occurrences)
    return any_hit, total_credit, total_occurrences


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
        any_hit, total_credit, total_occurrences = _keyword_expressions(terms)
        term_count = len(terms)
        score_expr = total_credit * literal(
            KEYWORD_COVERAGE_WEIGHT / term_count, Float
        ) + func.least(total_occurrences, literal(KEYWORD_FREQUENCY_CAP)) * literal(
            KEYWORD_FREQUENCY_WEIGHT / KEYWORD_FREQUENCY_CAP, Float
        )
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
