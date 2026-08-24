import logging
from collections.abc import AsyncGenerator
from typing import Annotated, Any

from fastapi import Depends
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncAttrs,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings

logger = logging.getLogger("app.infrastructure.database")


class Base(AsyncAttrs, DeclarativeBase):
    """Declarative base shared by all ORM models."""


def attach_pgvector(target: AsyncEngine) -> None:
    """Register the pgvector codec on each asyncpg connection."""

    async def _register_pgvector(raw_conn: object) -> None:
        from pgvector.asyncpg import register_vector

        try:
            await register_vector(raw_conn)
        except Exception as exc:  # noqa: BLE001
            logger.debug("pgvector codec not registered yet: %s", exc)

    @event.listens_for(target.sync_engine, "connect")
    def _on_connect(dbapi_connection: Any, _connection_record: Any) -> None:
        dbapi_connection.run_async(_register_pgvector)


engine = create_async_engine(settings.database_url, echo=False)
attach_pgvector(engine)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def prepare_schema(conn: Any) -> None:
    """Enable pgvector, create tables, and ensure the ANN index exists."""
    await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    await conn.run_sync(Base.metadata.create_all)
    await conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_chunks_embedding_hnsw "
            "ON chunks USING hnsw (embedding vector_cosine_ops)"
        )
    )


async def init_db() -> None:
    async with engine.begin() as conn:
        await prepare_schema(conn)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    async with async_session() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]
