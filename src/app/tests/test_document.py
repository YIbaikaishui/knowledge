import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.core.config import settings
from app.infrastructure.chunking import split_text
from app.modules.document.api.router import router
from app.modules.document.application import document_service
from app.modules.document.domain.model import Chunk
from app.modules.query.application import query_service

PASSWORD = "supersecret123"


async def auth_headers(client: AsyncClient, email: str = "alice@example.com") -> dict[str, str]:
    payload = {"email": email, "password": PASSWORD}
    await client.post("/auth/register", json=payload)
    login = await client.post("/auth/login", json=payload)
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_router_prefix() -> None:
    assert router.prefix == "/documents"


def test_split_text_overlap() -> None:
    parts = split_text("abcdefghij", size=4, overlap=1)
    assert parts == ["abcd", "defg", "ghij"]


def test_split_text_short() -> None:
    assert split_text("hi", size=500, overlap=50) == ["hi"]


async def test_ingest_into_default_library(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    response = await client.post(
        "/documents",
        json={"title": "Cats", "content": "Cats sleep in sunbeams."},
        headers=headers,
    )
    assert response.status_code == 201
    body = response.json()
    assert body["title"] == "Cats"
    assert body["status"] == "ready"
    listing = await client.get("/documents", headers=headers)
    assert listing.status_code == 200
    assert len(listing.json()) == 1


async def test_ingest_requires_auth(client: AsyncClient) -> None:
    response = await client.post("/documents", json={"title": "x", "content": "hello world"})
    assert response.status_code == 401


async def test_cannot_ingest_into_someone_elses_library(client: AsyncClient) -> None:
    alice = await auth_headers(client, "alice@example.com")
    libraries = await client.get("/libraries", headers=alice)
    alice_lib = libraries.json()[0]["id"]
    bob = await auth_headers(client, "bob@example.com")
    response = await client.post(
        "/documents",
        json={"title": "Nope", "content": "secret notes", "library_id": alice_lib},
        headers=bob,
    )
    assert response.status_code == 404


def _topic_vector(text: str) -> list[float]:
    """Deterministic stand-in for a semantic provider: cats vs everything else."""
    lowered = text.lower()
    vector = [0.0] * settings.embedding_dimension
    if any(word in lowered for word in ("cat", "feline", "kitten")):
        vector[0] = 1.0
    else:
        vector[1] = 1.0
    return vector


async def _chunk_embeddings(db_engine: AsyncEngine, document_id: int) -> list[list[float]]:
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    async with factory() as session:
        chunks = await session.scalars(
            select(Chunk).where(Chunk.document_id == document_id).order_by(Chunk.ordinal)
        )
        return [list(chunk.embedding) for chunk in chunks]


async def test_reindex_updates_embeddings_and_search_hits(
    client: AsyncClient, db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)
    cats = await client.post(
        "/documents",
        json={"title": "Cats", "content": "Cats sleep in sunbeams."},
        headers=headers,
    )
    assert cats.status_code == 201
    cats_id = cats.json()["id"]
    rice = await client.post(
        "/documents",
        json={"title": "Rice", "content": "Rice cooking instructions."},
        headers=headers,
    )
    assert rice.status_code == 201

    before = await _chunk_embeddings(db_engine, cats_id)
    assert len(before) == 1

    async def fake_embed_texts(texts: list[str]) -> list[list[float]]:
        return [_topic_vector(text) for text in texts]

    async def fake_embed_query(text: str) -> list[float]:
        return _topic_vector(text)

    monkeypatch.setattr(document_service, "embed_texts", fake_embed_texts)
    monkeypatch.setattr(query_service, "embed_query", fake_embed_query)

    response = await client.post(f"/documents/{cats_id}/reindex", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == cats_id
    assert body["title"] == "Cats"
    assert body["status"] == "ready"

    after = await _chunk_embeddings(db_engine, cats_id)
    assert after == [_topic_vector("Cats sleep in sunbeams.")]
    assert after != before

    hits = await client.post(
        "/queries", json={"q": "feline companion", "top_k": 2}, headers=headers
    )
    assert hits.status_code == 200
    items = hits.json()["items"]
    assert items
    assert items[0]["document_id"] == cats_id
    assert items[0]["document_title"] == "Cats"


async def test_reindex_dimension_mismatch_returns_409(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)
    created = await client.post(
        "/documents",
        json={"title": "Cats", "content": "Cats sleep in sunbeams."},
        headers=headers,
    )
    assert created.status_code == 201
    document_id = created.json()["id"]

    # The stored column is vector(1536); make the provider emit 8-dim vectors instead.
    monkeypatch.setattr(settings, "embedding_dimension", 8)

    response = await client.post(f"/documents/{document_id}/reindex", headers=headers)
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert "dimension" in detail.lower()
    assert "rebuild" in detail.lower()

    ingest = await client.post(
        "/documents", json={"title": "New", "content": "New note."}, headers=headers
    )
    assert ingest.status_code == 409


async def test_reindex_requires_owner(client: AsyncClient) -> None:
    alice = await auth_headers(client, "alice@example.com")
    created = await client.post(
        "/documents",
        json={"title": "Private", "content": "Alice-only notes."},
        headers=alice,
    )
    assert created.status_code == 201
    document_id = created.json()["id"]
    bob = await auth_headers(client, "bob@example.com")
    response = await client.post(f"/documents/{document_id}/reindex", headers=bob)
    assert response.status_code == 404


async def test_reindex_missing_document_returns_404(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    response = await client.post("/documents/999999/reindex", headers=headers)
    assert response.status_code == 404


async def test_reindex_requires_auth(client: AsyncClient) -> None:
    response = await client.post("/documents/1/reindex")
    assert response.status_code == 401
