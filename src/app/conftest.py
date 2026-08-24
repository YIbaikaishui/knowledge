from collections.abc import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.infrastructure.database import Base, attach_pgvector, get_session, prepare_schema
from app.main import app


@pytest.fixture
async def db_engine() -> AsyncGenerator[AsyncEngine, None]:
    """Rebuild schema in the app database for each test."""
    engine = create_async_engine(settings.database_url, echo=False)
    attach_pgvector(engine)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await prepare_schema(conn)
    except Exception as exc:  # noqa: BLE001  # surface DB connection errors as a clear message
        host = make_url(settings.database_url).render_as_string(hide_password=True)
        pytest.fail(
            f"Cannot connect to PostgreSQL ({host}). "
            "Create database `knowledge` with pgvector enabled. See `make db`. "
            f"({exc})"
        )
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.fixture
async def client(db_engine: AsyncEngine) -> AsyncGenerator[AsyncClient, None]:
    """ASGI test client with ``get_session`` overridden to hit the test schema."""
    factory = async_sessionmaker(db_engine, expire_on_commit=False)

    async def override_get_session():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()
