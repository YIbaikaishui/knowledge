"""Query DTOs."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

RetrievalMode = Literal["hybrid", "vector", "keyword"]
MatchSource = Literal["vector", "keyword"]


class QueryRequest(BaseModel):
    """Retrieve ranked chunks from one library."""

    q: str = Field(min_length=1)
    library_id: int | None = None
    top_k: int = Field(default=5, ge=1, le=50)
    mode: RetrievalMode = "hybrid"

    @field_validator("q")
    @classmethod
    def q_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("q must not be blank")
        return stripped


class AskRequest(QueryRequest):
    """Ask a question against one library; answered by the LLM when one is configured."""


class QueryHit(BaseModel):
    """One retrieved chunk plus source metadata and retrieval provenance."""

    chunk_id: int
    document_id: int
    document_title: str
    ordinal: int
    content: str
    #: Final ranking score: cosine (vector), keyword score, or RRF score (hybrid).
    score: float
    #: Reciprocal Rank Fusion score; only set in hybrid mode (equals ``score`` there).
    rrf_score: float | None = None
    #: 1-based rank in the vector candidate list; ``None`` when not retrieved by it.
    vector_rank: int | None = None
    #: 1-based rank in the keyword candidate list; ``None`` when not retrieved by it.
    keyword_rank: int | None = None
    vector_score: float | None = None
    keyword_score: float | None = None
    matched_by: list[MatchSource] = Field(default_factory=list)


class QueryResult(BaseModel):
    """Retrieval-only response: ranked chunks without a generated answer."""

    library_id: int
    mode: RetrievalMode = "hybrid"
    items: list[QueryHit]


class AskCitation(BaseModel):
    """A retrieved source the answer may cite; ``ref`` matches ``[ref]`` in the answer."""

    ref: int
    document_id: int
    title: str
    chunk_index: int
    score: float


class AskResult(BaseModel):
    """Answer response. ``retrieval_only`` keeps ``hits`` and leaves ``answer`` empty.

    ``mode`` is the answer mode (``llm`` or ``retrieval_only``); ``retrieval_mode``
    echoes the retrieval strategy requested (``hybrid``, ``vector`` or ``keyword``).
    """

    library_id: int
    mode: Literal["llm", "retrieval_only"]
    retrieval_mode: RetrievalMode = "hybrid"
    answer: str | None = None
    citations: list[AskCitation] = Field(default_factory=list)
    hits: list[QueryHit] = Field(default_factory=list)
    notice: str | None = None
