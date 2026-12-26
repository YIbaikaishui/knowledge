"""Query DTOs."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class QueryRequest(BaseModel):
    """Retrieve ranked chunks from one library."""

    q: str = Field(min_length=1)
    library_id: int | None = None
    top_k: int = Field(default=5, ge=1, le=50)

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
    """One retrieved chunk plus source metadata."""

    chunk_id: int
    document_id: int
    document_title: str
    ordinal: int
    content: str
    score: float


class QueryResult(BaseModel):
    """Retrieval-only response: ranked chunks without a generated answer."""

    library_id: int
    items: list[QueryHit]


class AskCitation(BaseModel):
    """A retrieved source the answer may cite; ``ref`` matches ``[ref]`` in the answer."""

    ref: int
    document_id: int
    title: str
    chunk_index: int
    score: float


class AskResult(BaseModel):
    """Answer response. ``retrieval_only`` keeps ``hits`` and leaves ``answer`` empty."""

    library_id: int
    mode: Literal["llm", "retrieval_only"]
    answer: str | None = None
    citations: list[AskCitation] = Field(default_factory=list)
    hits: list[QueryHit] = Field(default_factory=list)
    notice: str | None = None
