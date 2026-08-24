"""Query DTOs."""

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


class QueryHit(BaseModel):
    """One retrieved chunk plus source metadata."""

    chunk_id: int
    document_id: int
    document_title: str
    ordinal: int
    content: str
    score: float


class QueryResult(BaseModel):
    """Retrieval response. v1 does not include a generated answer."""

    library_id: int
    items: list[QueryHit]
