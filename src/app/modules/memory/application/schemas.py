"""Memory DTOs and pure normalisation helpers for titles, tags and source refs."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MemoryLayer = Literal["raw", "fact", "preference", "decision"]
RetrievalMode = Literal["hybrid", "vector", "keyword"]
MatchSource = Literal["vector", "keyword"]

DEFAULT_SCOPE = "global"
DEFAULT_LAYER: MemoryLayer = "fact"
MAX_CONTENT_LENGTH = 8000
MAX_SCOPE_LENGTH = 100
MAX_TITLE_LENGTH = 200
MAX_SOURCE_REF_LENGTH = 500
MAX_TAG_LENGTH = 50
MAX_TAGS = 20
MAX_TAGS_TEXT_LENGTH = 500
DEFAULT_LIST_LIMIT = 100
MAX_LIST_LIMIT = 500
MAX_SEARCH_TOP_K = 50

_WINDOWS_DRIVE = re.compile(r"^[A-Za-z]:")
#: Characters PostgreSQL text columns cannot store.
_NUL = "\x00"


def derive_title(content: str) -> str:
    """First non-empty line of ``content``, whitespace-collapsed and capped at 200 chars."""
    for line in content.splitlines():
        collapsed = " ".join(line.split())
        if collapsed:
            return collapsed[:MAX_TITLE_LENGTH]
    return content.strip()[:MAX_TITLE_LENGTH]


def normalize_tags(raw: list[str] | None) -> list[str]:
    """Split on commas, trim, drop empties and deduplicate (order preserved)."""
    tags: list[str] = []
    for item in raw or []:
        for part in str(item).split(","):
            tag = part.strip()
            if tag and tag not in tags:
                tags.append(tag)
    return tags


def validate_tags(raw: list[str] | None) -> list[str]:
    """Normalise ``raw`` and enforce count / per-tag / total length limits."""
    tags = normalize_tags(raw)
    if len(tags) > MAX_TAGS:
        raise ValueError(f"at most {MAX_TAGS} tags are allowed")
    if any(len(tag) > MAX_TAG_LENGTH for tag in tags):
        raise ValueError(f"each tag must be at most {MAX_TAG_LENGTH} characters")
    if len(tags_to_text(tags)) > MAX_TAGS_TEXT_LENGTH:
        raise ValueError(f"tags must be at most {MAX_TAGS_TEXT_LENGTH} characters in total")
    return tags


def tags_to_text(tags: list[str]) -> str:
    """Storage form of tags: comma-separated text."""
    return ",".join(tags)


def tags_from_text(text: str | None) -> list[str]:
    """API form of stored tags text; an empty string becomes ``[]``."""
    if not text:
        return []
    return [tag for tag in text.split(",") if tag]


def normalize_source_ref(raw: str | None) -> str | None:
    """Normalise a source reference to a relative POSIX form; empty becomes ``None``.

    Rejects NUL bytes, absolute paths (leading ``/`` or Windows drive letters) and
    ``..`` segments, so local absolute paths never end up in a memory.
    """
    if raw is None:
        return None
    value = raw.strip().replace("\\", "/")
    if not value:
        return None
    if _NUL in value:
        raise ValueError("source_ref must not contain NUL")
    if value.startswith("/") or _WINDOWS_DRIVE.match(value):
        raise ValueError("source_ref must be relative (no leading '/', no drive letter)")
    parts: list[str] = []
    for part in value.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            raise ValueError("source_ref must not contain '..' segments")
        parts.append(part)
    if not parts:
        return None
    normalized = "/".join(parts)
    if len(normalized) > MAX_SOURCE_REF_LENGTH:
        raise ValueError(f"source_ref must be at most {MAX_SOURCE_REF_LENGTH} characters")
    return normalized


def _clean_scope(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("scope must not be blank")
    return stripped


def _clean_title(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("title must not be blank")
    return stripped


def _clean_content(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("content must not be blank")
    return stripped


class MemoryCreate(BaseModel):
    """Payload for writing a memory. ``embedding`` is always derived from ``content``."""

    content: str = Field(min_length=1, max_length=MAX_CONTENT_LENGTH)
    scope: str = Field(default=DEFAULT_SCOPE, max_length=MAX_SCOPE_LENGTH)
    layer: MemoryLayer = DEFAULT_LAYER
    title: str | None = Field(default=None, max_length=MAX_TITLE_LENGTH)
    tags: list[str] = Field(default_factory=list)
    source_ref: str | None = Field(default=None, max_length=MAX_SOURCE_REF_LENGTH)

    @field_validator("content")
    @classmethod
    def content_not_blank(cls, value: str) -> str:
        return _clean_content(value)

    @field_validator("scope")
    @classmethod
    def scope_not_blank(cls, value: str) -> str:
        return _clean_scope(value)

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, value: str | None) -> str | None:
        return None if value is None else _clean_title(value)

    @field_validator("tags")
    @classmethod
    def tags_valid(cls, value: list[str]) -> list[str]:
        return validate_tags(value)

    @field_validator("source_ref")
    @classmethod
    def source_ref_valid(cls, value: str | None) -> str | None:
        return normalize_source_ref(value)


class MemoryUpdate(BaseModel):
    """Payload for editing a memory. Omitted (or ``null``) fields stay unchanged.

    ``source_ref: null`` is the one exception: it clears the stored reference.
    """

    content: str | None = Field(default=None, min_length=1, max_length=MAX_CONTENT_LENGTH)
    scope: str | None = Field(default=None, max_length=MAX_SCOPE_LENGTH)
    layer: MemoryLayer | None = None
    title: str | None = Field(default=None, max_length=MAX_TITLE_LENGTH)
    tags: list[str] | None = None
    source_ref: str | None = Field(default=None, max_length=MAX_SOURCE_REF_LENGTH)

    @field_validator("content")
    @classmethod
    def content_not_blank(cls, value: str | None) -> str | None:
        return None if value is None else _clean_content(value)

    @field_validator("scope")
    @classmethod
    def scope_not_blank(cls, value: str | None) -> str | None:
        return None if value is None else _clean_scope(value)

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, value: str | None) -> str | None:
        return None if value is None else _clean_title(value)

    @field_validator("tags")
    @classmethod
    def tags_valid(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else validate_tags(value)

    @field_validator("source_ref")
    @classmethod
    def source_ref_valid(cls, value: str | None) -> str | None:
        return normalize_source_ref(value)


class MemoryRead(BaseModel):
    """Response schema for a memory. The embedding vector is never exposed."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    scope: str
    layer: MemoryLayer
    title: str
    content: str
    tags: list[str]
    source_ref: str | None
    created_at: datetime
    updated_at: datetime

    @field_validator("tags", mode="before")
    @classmethod
    def split_stored_tags(cls, value: object) -> object:
        if isinstance(value, str):
            return tags_from_text(value)
        if isinstance(value, (list, tuple)):
            return [tag for tag in value if isinstance(tag, str) and tag]
        return value


class MemorySearchRequest(BaseModel):
    """Retrieve ranked memories of the current user across one scope / layer or all."""

    q: str = Field(min_length=1)
    scope: str | None = Field(default=None, max_length=MAX_SCOPE_LENGTH)
    layer: MemoryLayer | None = None
    mode: RetrievalMode = "hybrid"
    top_k: int = Field(default=5, ge=1, le=MAX_SEARCH_TOP_K)

    @field_validator("q")
    @classmethod
    def q_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("q must not be blank")
        return stripped

    @field_validator("scope")
    @classmethod
    def scope_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class MemoryHit(MemoryRead):
    """One retrieved memory plus retrieval provenance (same semantics as ``QueryHit``)."""

    #: Final ranking score: cosine (vector), keyword score, or RRF score (hybrid).
    score: float
    #: Reciprocal Rank Fusion score; only set in hybrid mode (equals ``score`` there).
    rrf_score: float | None = None
    vector_rank: int | None = None
    keyword_rank: int | None = None
    vector_score: float | None = None
    keyword_score: float | None = None
    matched_by: list[MatchSource] = Field(default_factory=list)


class MemorySearchResult(BaseModel):
    """Retrieval response: the requested mode echoed back plus ranked memories."""

    mode: RetrievalMode = "hybrid"
    items: list[MemoryHit]
