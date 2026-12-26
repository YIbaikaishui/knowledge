"""SQLAlchemy type for PostgreSQL ``vector`` columns (pgvector)."""

from typing import Any

from sqlalchemy import cast
from sqlalchemy.engine import Dialect
from sqlalchemy.types import String, TypeDecorator, UserDefinedType


class PgVector(UserDefinedType):
    """PostgreSQL ``vector`` column from the pgvector extension."""

    cache_ok = True

    def __init__(self, dim: int) -> None:
        self.dim = dim

    def get_col_spec(self, **_kw: object) -> str:
        return f"VECTOR({self.dim})"


class EmbeddingVector(TypeDecorator):
    """Stores a list of floats as a pgvector ``VECTOR(n)`` value.

    Bind the Python list as-is so the asyncpg pgvector codec can encode it.
    """

    impl = String
    cache_ok = True

    def __init__(self, dim: int) -> None:
        super().__init__()
        self.dim = dim

    def load_dialect_impl(self, dialect: Dialect):
        return dialect.type_descriptor(PgVector(self.dim))

    def bind_expression(self, bindvalue: Any) -> Any:
        """Cast every bound parameter so batch inserts keep the pgvector codec.

        SQLAlchemy's ``insertmanyvalues`` wraps multi-row inserts in an untyped
        ``VALUES`` list for asyncpg, which then infers the embedding parameter as
        ``text`` instead of ``vector`` and rejects a float list. An explicit cast
        on the parameter keeps the inferred type ``vector`` on both paths.
        """
        return cast(bindvalue, PgVector(self.dim))

    def process_bind_param(self, value: list[float] | None, dialect: Dialect) -> Any:
        return value

    def process_result_value(self, value: object, dialect: Dialect) -> list[float] | None:
        if value is None:
            return None
        to_list = getattr(value, "to_list", None)
        if callable(to_list):
            return [float(x) for x in to_list()]
        if isinstance(value, str):
            inner = value.strip()[1:-1] if value.strip().startswith("[") else value
            if not inner.strip():
                return []
            return [float(x) for x in inner.split(",")]
        return [float(x) for x in value]  # type: ignore[arg-type]
