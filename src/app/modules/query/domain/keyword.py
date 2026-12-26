"""Keyword tokenisation and scoring constants for the lexical retrieval path.

Pure functions and constants only (no I/O). The SQL adapter in
``infrastructure/chunk_repository.py`` builds a parameterised scoring expression
from these constants, so the ranking rule is defined in one place.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

KeywordKind = Literal["ascii", "cjk"]

#: Upper bound on distinct terms taken from one query (keeps the SQL expression bounded).
MAX_KEYWORD_TERMS = 32

#: Common English function words dropped when the query has other terms left.
ASCII_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "of",
        "to",
        "in",
        "on",
        "at",
        "for",
        "and",
        "or",
        "is",
        "are",
        "was",
        "were",
        "be",
        "by",
        "with",
        "as",
        "it",
        "this",
        "that",
        "from",
    }
)

#: Credit for an ASCII term: whole-word match, substring-only match (e.g. ``quota``
#: inside ``ERR_QUOTA_EXCEEDED``), or no match.
KEYWORD_ASCII_WORD_CREDIT = 1.0
KEYWORD_ASCII_SUBSTRING_CREDIT = 0.5
#: CJK terms have no word boundaries: any substring hit earns full credit.
KEYWORD_CJK_HIT_CREDIT = 1.0

#: ``score = COVERAGE_WEIGHT * coverage + FREQUENCY_WEIGHT * frequency`` in [0, 1].
KEYWORD_COVERAGE_WEIGHT = 0.8
KEYWORD_FREQUENCY_WEIGHT = 0.2
#: Total occurrences are capped at this value before normalising to [0, 1].
KEYWORD_FREQUENCY_CAP = 10

_CJK_RANGES = r"\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
_TOKEN_PATTERN = re.compile(rf"[A-Za-z0-9_]+|[{_CJK_RANGES}]+")
_CJK_PATTERN = re.compile(rf"[{_CJK_RANGES}]")


@dataclass(frozen=True)
class KeywordTerm:
    """A single lexical term and how it should be matched in SQL."""

    text: str
    kind: KeywordKind


def extract_keyword_terms(query: str) -> list[KeywordTerm]:
    """Split ``query`` into deduplicated ASCII words and CJK substrings/bigrams.

    - ASCII runs ``[A-Za-z0-9_]+`` are lowercased; single characters are dropped.
    - CJK runs keep the whole run; runs of 3+ characters also contribute every
      overlapping 2-gram (2-character runs are their own bigram).
    - ASCII stopwords are dropped when at least one other term remains.
    - Order is deterministic (ASCII terms first, then CJK terms) and capped at
      :data:`MAX_KEYWORD_TERMS`.
    """
    ascii_terms: list[str] = []
    cjk_terms: list[str] = []
    seen: set[str] = set()
    for match in _TOKEN_PATTERN.finditer(query):
        token = match.group(0)
        if _CJK_PATTERN.match(token):
            candidates = [token]
            if len(token) >= 3:
                candidates.extend(token[index : index + 2] for index in range(len(token) - 1))
            for candidate in candidates:
                if candidate not in seen:
                    seen.add(candidate)
                    cjk_terms.append(candidate)
        else:
            lowered = token.lower()
            if len(lowered) < 2 or lowered in seen:
                continue
            seen.add(lowered)
            ascii_terms.append(lowered)

    if len(ascii_terms) + len(cjk_terms) > 1:
        ascii_terms = [term for term in ascii_terms if term not in ASCII_STOPWORDS]

    terms = [KeywordTerm(term, "ascii") for term in ascii_terms]
    terms.extend(KeywordTerm(term, "cjk") for term in cjk_terms)
    return terms[:MAX_KEYWORD_TERMS]
