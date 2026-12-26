"""Shared SQLAlchemy expression builders for the keyword retrieval path.

The scoring rule is defined once by the constants in
``app/modules/query/domain/keyword.py`` and built here as parameterised SQL
expressions over an arbitrary text haystack, so both chunk search and memory
search rank lexical matches identically.
"""

from __future__ import annotations

import operator
from functools import reduce

from sqlalchemy import Float, case, func, literal, or_
from sqlalchemy.sql.elements import ColumnElement

from app.modules.query.domain.keyword import (
    KEYWORD_ASCII_SUBSTRING_CREDIT,
    KEYWORD_ASCII_WORD_CREDIT,
    KEYWORD_CJK_HIT_CREDIT,
    KEYWORD_COVERAGE_WEIGHT,
    KEYWORD_FREQUENCY_CAP,
    KEYWORD_FREQUENCY_WEIGHT,
    KeywordTerm,
)


def keyword_score_expressions(
    haystack: ColumnElement[str],
    terms: list[KeywordTerm],
) -> tuple[ColumnElement[bool], ColumnElement[float], ColumnElement[int]]:
    """Build parameterised SQL expressions for hit filter, credit sum and occurrence sum.

    Every term, regex pattern and weight is passed as a bound parameter; nothing is
    interpolated into SQL text. ``lower(haystack)`` is the text both paths look at:
    ASCII terms use an explicit word-boundary regex (not adjacent to ``[a-z0-9_]``)
    for full credit and a ``strpos`` substring check for half credit; CJK terms use
    ``strpos`` only. The lookaround is locale-independent and treats CJK characters
    next to an identifier (``返回ERR_QUOTA_EXCEEDED，``) as word boundaries.
    """
    lower_content = func.lower(haystack)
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


def keyword_score_expression(
    haystack: ColumnElement[str],
    terms: list[KeywordTerm],
) -> tuple[ColumnElement[bool], ColumnElement[float], ColumnElement[int]]:
    """Return ``(any_hit, score, total_occurrences)`` for ``terms`` over ``haystack``.

    ``score = COVERAGE_WEIGHT * coverage + FREQUENCY_WEIGHT * frequency`` in ``[0, 1]``,
    where coverage is the mean per-term credit and frequency is the capped total
    occurrence count normalised to ``[0, 1]``. ``terms`` must be non-empty.
    """
    any_hit, total_credit, total_occurrences = keyword_score_expressions(haystack, terms)
    term_count = len(terms)
    score = total_credit * literal(KEYWORD_COVERAGE_WEIGHT / term_count, Float) + func.least(
        total_occurrences, literal(KEYWORD_FREQUENCY_CAP)
    ) * literal(KEYWORD_FREQUENCY_WEIGHT / KEYWORD_FREQUENCY_CAP, Float)
    return any_hit, score, total_occurrences
