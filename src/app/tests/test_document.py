import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.core.config import settings
from app.infrastructure.chunking import split_text
from app.infrastructure.embeddings import EmbeddingError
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


async def test_ingest_long_document_splits_into_multiple_chunks(
    client: AsyncClient, db_engine: AsyncEngine
) -> None:
    headers = await auth_headers(client)
    content = "The quick brown fox jumps over the lazy dog. " * 30
    response = await client.post(
        "/documents", json={"title": "Long", "content": content}, headers=headers
    )
    assert response.status_code == 201
    document_id = response.json()["id"]
    expected = split_text(content, settings.chunk_size, settings.chunk_overlap)
    assert len(expected) > 1
    chunks = await _chunk_embeddings(db_engine, document_id)
    assert len(chunks) == len(expected)


async def test_upload_markdown_derives_title_and_is_searchable(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    response = await client.post(
        "/documents/upload",
        files={"file": ("notes.md", "# 猫\n\nCats sleep in sunbeams.".encode(), "text/markdown")},
        headers=headers,
    )
    assert response.status_code == 201
    body = response.json()
    assert body["title"] == "notes"
    assert body["content"] == "# 猫\n\nCats sleep in sunbeams."
    assert body["status"] == "ready"

    listing = await client.get("/documents", headers=headers)
    assert [item["title"] for item in listing.json()] == ["notes"]

    hits = await client.post(
        "/queries", json={"q": "# 猫\n\nCats sleep in sunbeams.", "top_k": 3}, headers=headers
    )
    assert hits.status_code == 200
    assert hits.json()["items"][0]["document_id"] == body["id"]


async def test_upload_accepts_explicit_title_library_and_all_supported_suffixes(
    client: AsyncClient,
) -> None:
    headers = await auth_headers(client)
    created_library = await client.post("/libraries", json={"name": "Uploads"}, headers=headers)
    library_id = created_library.json()["id"]

    suffixes = (".txt", ".md", ".markdown", ".json", ".csv")
    for index, suffix in enumerate(suffixes):
        response = await client.post(
            "/documents/upload",
            files={"file": (f"data{suffix}", f"payload {index}".encode(), "text/plain")},
            data={"title": f"Upload {index}", "library_id": str(library_id)},
            headers=headers,
        )
        assert response.status_code == 201, (suffix, response.text)
        body = response.json()
        assert body["title"] == f"Upload {index}"
        assert body["library_id"] == library_id
        assert body["content"] == f"payload {index}"

    listing = await client.get("/documents", params={"library_id": library_id}, headers=headers)
    assert len(listing.json()) == len(suffixes)


async def test_upload_blank_title_falls_back_to_filename_stem(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    response = await client.post(
        "/documents/upload",
        files={"file": ("meeting.notes.txt", b"Action items for Friday.", "text/plain")},
        data={"title": "   "},
        headers=headers,
    )
    assert response.status_code == 201
    assert response.json()["title"] == "meeting.notes"


async def test_upload_rejects_unsupported_extension(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    for filename in ("report.pdf", "archive.zip", "noext", ".txt"):
        response = await client.post(
            "/documents/upload",
            files={"file": (filename, b"plain bytes", "application/octet-stream")},
            headers=headers,
        )
        assert response.status_code == 415, filename
        assert "Unsupported file type" in response.json()["detail"]


async def test_upload_rejects_binary_and_non_utf8_text(client: AsyncClient) -> None:
    headers = await auth_headers(client)

    non_utf8 = await client.post(
        "/documents/upload",
        files={"file": ("garbled.txt", b"\xff\xfe\x80\x81", "text/plain")},
        headers=headers,
    )
    assert non_utf8.status_code == 400
    assert "UTF-8" in non_utf8.json()["detail"]

    binary = await client.post(
        "/documents/upload",
        files={"file": ("blob.txt", b"abc\x00def\x00", "text/plain")},
        headers=headers,
    )
    assert binary.status_code == 400
    assert "binary" in binary.json()["detail"].lower()

    stale = await client.get("/documents", headers=headers)
    assert stale.json() == []


async def test_upload_rejects_empty_file(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    for raw in (b"", b"   \n\t  "):
        response = await client.post(
            "/documents/upload",
            files={"file": ("empty.txt", raw, "text/plain")},
            headers=headers,
        )
        assert response.status_code == 400
        assert "no text content" in response.json()["detail"]


async def test_upload_rejects_oversized_file(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    response = await client.post(
        "/documents/upload",
        files={"file": ("big.txt", b"a" * (2 * 1024 * 1024 + 1), "text/plain")},
        headers=headers,
    )
    assert response.status_code == 413
    assert "2 MB" in response.json()["detail"]


async def test_upload_requires_auth_and_owned_library(client: AsyncClient) -> None:
    anonymous = await client.post(
        "/documents/upload", files={"file": ("notes.txt", b"hello", "text/plain")}
    )
    assert anonymous.status_code == 401

    alice = await auth_headers(client, "alice@example.com")
    libraries = await client.get("/libraries", headers=alice)
    alice_lib = libraries.json()[0]["id"]
    bob = await auth_headers(client, "bob@example.com")
    response = await client.post(
        "/documents/upload",
        files={"file": ("notes.txt", b"hello", "text/plain")},
        data={"library_id": str(alice_lib)},
        headers=bob,
    )
    assert response.status_code == 404


async def test_get_document_detail_and_cross_user_404(client: AsyncClient) -> None:
    alice = await auth_headers(client, "alice@example.com")
    created = await client.post(
        "/documents",
        json={"title": "Private", "content": "Alice-only notes."},
        headers=alice,
    )
    document_id = created.json()["id"]

    detail = await client.get(f"/documents/{document_id}", headers=alice)
    assert detail.status_code == 200
    assert detail.json()["content"] == "Alice-only notes."
    assert detail.json()["title"] == "Private"

    bob = await auth_headers(client, "bob@example.com")
    hidden = await client.get(f"/documents/{document_id}", headers=bob)
    assert hidden.status_code == 404


async def test_patch_title_only_keeps_content_and_chunks(
    client: AsyncClient, db_engine: AsyncEngine
) -> None:
    headers = await auth_headers(client)
    created = await client.post(
        "/documents",
        json={"title": "Old title", "content": "Cats sleep in sunbeams."},
        headers=headers,
    )
    document_id = created.json()["id"]
    chunks_before = await _chunk_embeddings(db_engine, document_id)

    renamed = await client.patch(
        f"/documents/{document_id}", json={"title": "  New title  "}, headers=headers
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "New title"
    assert renamed.json()["content"] == "Cats sleep in sunbeams."
    assert await _chunk_embeddings(db_engine, document_id) == chunks_before

    blank = await client.patch(f"/documents/{document_id}", json={"title": "   "}, headers=headers)
    assert blank.status_code == 422

    noop = await client.patch(f"/documents/{document_id}", json={}, headers=headers)
    assert noop.status_code == 200
    assert noop.json()["title"] == "New title"


async def test_patch_content_rechunks_and_search_hits_new_content(
    client: AsyncClient, db_engine: AsyncEngine
) -> None:
    headers = await auth_headers(client)
    created = await client.post(
        "/documents",
        json={"title": "Notes", "content": "Cats sleep in sunbeams."},
        headers=headers,
    )
    document_id = created.json()["id"]
    chunks_before = await _chunk_embeddings(db_engine, document_id)

    new_content = "Quantum computing relies on qubits and superposition."
    updated = await client.patch(
        f"/documents/{document_id}",
        json={"title": "Quantum", "content": new_content},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Quantum"
    assert updated.json()["content"] == new_content

    detail = await client.get(f"/documents/{document_id}", headers=headers)
    assert detail.json()["title"] == "Quantum"
    assert detail.json()["content"] == new_content

    chunks_after = await _chunk_embeddings(db_engine, document_id)
    assert len(chunks_after) == 1
    assert chunks_after != chunks_before

    new_hits = await client.post("/queries", json={"q": new_content, "top_k": 5}, headers=headers)
    assert new_hits.status_code == 200
    items = new_hits.json()["items"]
    assert [item["content"] for item in items] == [new_content]
    assert items[0]["document_title"] == "Quantum"

    old_hits = await client.post(
        "/queries", json={"q": "Cats sleep in sunbeams.", "top_k": 5}, headers=headers
    )
    assert all("Cats" not in item["content"] for item in old_hits.json()["items"])


async def test_patch_long_content_replaces_chunks_with_multiple_slices(
    client: AsyncClient, db_engine: AsyncEngine
) -> None:
    headers = await auth_headers(client)
    created = await client.post(
        "/documents", json={"title": "Short", "content": "One line."}, headers=headers
    )
    document_id = created.json()["id"]
    assert len(await _chunk_embeddings(db_engine, document_id)) == 1

    long_content = "alpha-" * 200
    updated = await client.patch(
        f"/documents/{document_id}", json={"content": long_content}, headers=headers
    )
    assert updated.status_code == 200
    chunks = await _chunk_embeddings(db_engine, document_id)
    assert len(chunks) == len(split_text(long_content, settings.chunk_size, settings.chunk_overlap))
    assert len(chunks) > 1


async def test_patch_empty_content_rejected(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    created = await client.post(
        "/documents", json={"title": "Keep", "content": "Important notes."}, headers=headers
    )
    document_id = created.json()["id"]

    whitespace = await client.patch(
        f"/documents/{document_id}", json={"content": "   \n "}, headers=headers
    )
    assert whitespace.status_code == 400

    empty_string = await client.patch(
        f"/documents/{document_id}", json={"content": ""}, headers=headers
    )
    assert empty_string.status_code == 422

    detail = await client.get(f"/documents/{document_id}", headers=headers)
    assert detail.json()["content"] == "Important notes."


async def test_patch_content_dimension_mismatch_returns_409_and_keeps_old_data(
    client: AsyncClient, db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)
    created = await client.post(
        "/documents",
        json={"title": "Cats", "content": "Cats sleep in sunbeams."},
        headers=headers,
    )
    document_id = created.json()["id"]
    chunks_before = await _chunk_embeddings(db_engine, document_id)

    # The stored column is vector(1536); make the provider emit 8-dim vectors instead.
    monkeypatch.setattr(settings, "embedding_dimension", 8)
    response = await client.patch(
        f"/documents/{document_id}",
        json={"title": "Changed", "content": "New body that will not be stored."},
        headers=headers,
    )

    assert response.status_code == 409
    assert "dimension" in response.json()["detail"].lower()

    detail = await client.get(f"/documents/{document_id}", headers=headers)
    assert detail.json()["title"] == "Cats"
    assert detail.json()["content"] == "Cats sleep in sunbeams."
    assert await _chunk_embeddings(db_engine, document_id) == chunks_before


async def test_patch_requires_owner_and_existing_document(client: AsyncClient) -> None:
    alice = await auth_headers(client, "alice@example.com")
    created = await client.post(
        "/documents",
        json={"title": "Alice", "content": "Alice-only notes."},
        headers=alice,
    )
    document_id = created.json()["id"]

    bob = await auth_headers(client, "bob@example.com")
    forbidden = await client.patch(
        f"/documents/{document_id}", json={"title": "Stolen"}, headers=bob
    )
    assert forbidden.status_code == 404

    missing = await client.patch("/documents/999999", json={"title": "Nope"}, headers=alice)
    assert missing.status_code == 404

    anonymous = await client.patch(f"/documents/{document_id}", json={"title": "Anon"})
    assert anonymous.status_code == 401

    detail = await client.get(f"/documents/{document_id}", headers=alice)
    assert detail.json()["title"] == "Alice"


async def _chunks_of(
    db_engine: AsyncEngine, document_id: int
) -> list[tuple[int, str, list[float]]]:
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    async with factory() as session:
        chunks = await session.scalars(
            select(Chunk).where(Chunk.document_id == document_id).order_by(Chunk.ordinal, Chunk.id)
        )
        return [(chunk.ordinal, chunk.content, list(chunk.embedding)) for chunk in chunks]


async def test_list_document_chunks_returns_ordered_previews_without_embeddings(
    client: AsyncClient,
) -> None:
    headers = await auth_headers(client)
    content = "The quick brown fox jumps over the lazy dog. " * 30
    created = await client.post(
        "/documents", json={"title": "Long", "content": content}, headers=headers
    )
    assert created.status_code == 201
    document_id = created.json()["id"]
    expected = split_text(content, settings.chunk_size, settings.chunk_overlap)
    assert len(expected) > 1

    response = await client.get(f"/documents/{document_id}/chunks", headers=headers)
    assert response.status_code == 200
    chunks = response.json()
    assert [item["chunk_index"] for item in chunks] == list(range(len(expected)))
    assert [item["content"] for item in chunks] == expected
    assert [item["char_count"] for item in chunks] == [len(part) for part in expected]
    for item in chunks:
        assert set(item) == {"chunk_index", "char_count", "content"}


async def test_list_document_chunks_hides_other_users_missing_and_anonymous(
    client: AsyncClient,
) -> None:
    alice = await auth_headers(client, "alice@example.com")
    created = await client.post(
        "/documents", json={"title": "Private", "content": "Alice-only notes."}, headers=alice
    )
    document_id = created.json()["id"]

    bob = await auth_headers(client, "bob@example.com")
    assert (await client.get(f"/documents/{document_id}/chunks", headers=bob)).status_code == 404
    assert (await client.get("/documents/999999/chunks", headers=alice)).status_code == 404
    assert (await client.get(f"/documents/{document_id}/chunks")).status_code == 401


async def test_batch_reindex_recomputes_current_library_then_all_libraries(
    client: AsyncClient, db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)
    cats = await client.post(
        "/documents", json={"title": "Cats", "content": "Cats sleep in sunbeams."}, headers=headers
    )
    rice = await client.post(
        "/documents",
        json={"title": "Rice", "content": "Rice cooking instructions."},
        headers=headers,
    )
    cats_id = cats.json()["id"]
    rice_id = rice.json()["id"]
    other_library = await client.post("/libraries", json={"name": "Other"}, headers=headers)
    other_library_id = other_library.json()["id"]
    quotes = await client.post(
        "/documents",
        json={
            "title": "Quotes",
            "content": "Feline companions purr softly.",
            "library_id": other_library_id,
        },
        headers=headers,
    )
    quotes_id = quotes.json()["id"]

    cats_before = await _chunk_embeddings(db_engine, cats_id)
    quotes_before = await _chunk_embeddings(db_engine, quotes_id)

    async def fake_embed_texts(texts: list[str]) -> list[list[float]]:
        return [_topic_vector(text) for text in texts]

    async def fake_embed_query(text: str) -> list[float]:
        return _topic_vector(text)

    monkeypatch.setattr(document_service, "embed_texts", fake_embed_texts)
    monkeypatch.setattr(query_service, "embed_query", fake_embed_query)

    scoped = await client.post(
        "/documents/reindex", params={"library_id": other_library_id}, headers=headers
    )
    assert scoped.status_code == 200, scoped.text
    assert scoped.json() == {"reindexed_documents": 1, "reindexed_chunks": 1}
    assert await _chunk_embeddings(db_engine, quotes_id) == [
        _topic_vector("Feline companions purr softly.")
    ]
    assert await _chunk_embeddings(db_engine, quotes_id) != quotes_before
    assert await _chunk_embeddings(db_engine, cats_id) == cats_before

    everything = await client.post("/documents/reindex", headers=headers)
    assert everything.status_code == 200, everything.text
    assert everything.json() == {"reindexed_documents": 3, "reindexed_chunks": 3}
    assert await _chunk_embeddings(db_engine, cats_id) == [_topic_vector("Cats sleep in sunbeams.")]
    assert await _chunk_embeddings(db_engine, rice_id) == [
        _topic_vector("Rice cooking instructions.")
    ]

    hits = await client.post(
        "/queries", json={"q": "feline companion", "top_k": 2}, headers=headers
    )
    assert hits.status_code == 200
    items = hits.json()["items"]
    assert items
    assert items[0]["document_id"] in {cats_id, quotes_id}
    assert items[0]["content"] in {"Cats sleep in sunbeams.", "Feline companions purr softly."}


async def test_batch_reindex_dimension_mismatch_returns_409_and_keeps_old_vectors(
    client: AsyncClient, db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)
    cats = await client.post(
        "/documents", json={"title": "Cats", "content": "Cats sleep in sunbeams."}, headers=headers
    )
    rice = await client.post(
        "/documents",
        json={"title": "Rice", "content": "Rice cooking instructions."},
        headers=headers,
    )
    cats_id = cats.json()["id"]
    rice_id = rice.json()["id"]
    cats_before = await _chunk_embeddings(db_engine, cats_id)
    rice_before = await _chunk_embeddings(db_engine, rice_id)

    # The stored column is vector(1536); make the hash provider emit 8-dim vectors instead.
    monkeypatch.setattr(settings, "embedding_dimension", 8)

    response = await client.post("/documents/reindex", headers=headers)
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert "dimension" in detail.lower()
    assert "rebuild" in detail.lower()

    assert await _chunk_embeddings(db_engine, cats_id) == cats_before
    assert await _chunk_embeddings(db_engine, rice_id) == rice_before


async def test_batch_reindex_provider_failure_returns_502_and_keeps_old_vectors(
    client: AsyncClient, db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)
    created = await client.post(
        "/documents", json={"title": "Cats", "content": "Cats sleep in sunbeams."}, headers=headers
    )
    document_id = created.json()["id"]
    before = await _chunk_embeddings(db_engine, document_id)

    async def failing_embed_texts(texts: list[str]) -> list[list[float]]:
        raise EmbeddingError("embedding request failed")

    monkeypatch.setattr(document_service, "embed_texts", failing_embed_texts)

    response = await client.post("/documents/reindex", headers=headers)
    assert response.status_code == 502
    assert "embedding request failed" in response.json()["detail"]
    assert await _chunk_embeddings(db_engine, document_id) == before


async def test_batch_reindex_is_limited_to_owner_libraries(
    client: AsyncClient, db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    alice = await auth_headers(client, "alice@example.com")
    created = await client.post(
        "/documents", json={"title": "Private", "content": "Alice-only notes."}, headers=alice
    )
    document_id = created.json()["id"]
    alice_library = (await client.get("/libraries", headers=alice)).json()[0]["id"]
    before = await _chunk_embeddings(db_engine, document_id)

    async def fake_embed_texts(texts: list[str]) -> list[list[float]]:
        return [_topic_vector(text) for text in texts]

    monkeypatch.setattr(document_service, "embed_texts", fake_embed_texts)

    bob = await auth_headers(client, "bob@example.com")
    bob_all = await client.post("/documents/reindex", headers=bob)
    assert bob_all.status_code == 200
    assert bob_all.json() == {"reindexed_documents": 0, "reindexed_chunks": 0}
    bob_foreign = await client.post(
        "/documents/reindex", params={"library_id": alice_library}, headers=bob
    )
    assert bob_foreign.status_code == 404
    missing = await client.post("/documents/reindex", params={"library_id": 999999}, headers=alice)
    assert missing.status_code == 404
    anonymous = await client.post("/documents/reindex")
    assert anonymous.status_code == 401

    empty_library = await client.post("/libraries", json={"name": "Empty"}, headers=alice)
    empty = await client.post(
        "/documents/reindex", params={"library_id": empty_library.json()["id"]}, headers=alice
    )
    assert empty.status_code == 200
    assert empty.json() == {"reindexed_documents": 0, "reindexed_chunks": 0}
    assert await _chunk_embeddings(db_engine, document_id) == before


async def test_list_documents_supports_limit_and_offset(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    for index in range(5):
        created = await client.post(
            "/documents",
            json={"title": f"Doc {index}", "content": f"Body {index}"},
            headers=headers,
        )
        assert created.status_code == 201

    everything = await client.get("/documents", headers=headers)
    assert everything.status_code == 200
    assert [item["title"] for item in everything.json()] == [f"Doc {index}" for index in range(5)]

    first_page = await client.get("/documents", params={"limit": 2}, headers=headers)
    assert first_page.status_code == 200
    first_items = first_page.json()
    assert [item["title"] for item in first_items] == ["Doc 0", "Doc 1"]
    assert set(first_items[0]) == {
        "id",
        "library_id",
        "title",
        "content",
        "status",
        "error",
        "source_path",
        "content_hash",
        "created_at",
    }
    # Manual documents never carry sync metadata.
    assert first_items[0]["source_path"] is None
    assert first_items[0]["content_hash"] is not None

    window = await client.get("/documents", params={"limit": 2, "offset": 2}, headers=headers)
    assert [item["title"] for item in window.json()] == ["Doc 2", "Doc 3"]

    tail = await client.get("/documents", params={"offset": 4}, headers=headers)
    assert [item["title"] for item in tail.json()] == ["Doc 4"]

    beyond = await client.get("/documents", params={"limit": 2, "offset": 10}, headers=headers)
    assert beyond.status_code == 200
    assert beyond.json() == []


async def test_list_documents_pagination_stays_inside_library(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    for index in range(3):
        await client.post(
            "/documents",
            json={"title": f"Default {index}", "content": f"Body {index}"},
            headers=headers,
        )
    other = await client.post("/libraries", json={"name": "Other"}, headers=headers)
    other_id = other.json()["id"]
    for index in range(2):
        await client.post(
            "/documents",
            json={
                "title": f"Other {index}",
                "content": f"Other body {index}",
                "library_id": other_id,
            },
            headers=headers,
        )

    response = await client.get(
        "/documents", params={"library_id": other_id, "limit": 1, "offset": 1}, headers=headers
    )
    assert response.status_code == 200
    assert [item["title"] for item in response.json()] == ["Other 1"]


async def test_list_documents_default_limit_is_100(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert document_service.DEFAULT_LIST_LIMIT == 100
    headers = await auth_headers(client)
    for index in range(3):
        await client.post(
            "/documents",
            json={"title": f"Doc {index}", "content": f"Body {index}"},
            headers=headers,
        )

    # Lower the default cap to check that omitting `limit` applies it; an explicit limit wins.
    monkeypatch.setattr(document_service, "DEFAULT_LIST_LIMIT", 2)
    default_page = await client.get("/documents", headers=headers)
    assert [item["title"] for item in default_page.json()] == ["Doc 0", "Doc 1"]
    explicit = await client.get("/documents", params={"limit": 3}, headers=headers)
    assert len(explicit.json()) == 3


@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": -1}, {"limit": 501}, {"offset": -1}, {"limit": "abc"}],
)
async def test_list_documents_rejects_invalid_pagination(client: AsyncClient, params: dict) -> None:
    headers = await auth_headers(client)
    response = await client.get("/documents", params=params, headers=headers)
    assert response.status_code == 422
