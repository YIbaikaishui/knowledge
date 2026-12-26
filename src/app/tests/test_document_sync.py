"""DB-backed tests for incremental document sync (``POST /documents/sync``)."""

import hashlib

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.core.config import settings
from app.infrastructure.database import prepare_schema
from app.infrastructure.embeddings import EmbeddingError
from app.modules.document.application import document_service
from app.modules.document.domain.model import Chunk

PASSWORD = "supersecret123"


async def auth_headers(client: AsyncClient, email: str = "alice@example.com") -> dict[str, str]:
    payload = {"email": email, "password": PASSWORD}
    await client.post("/auth/register", json=payload)
    login = await client.post("/auth/login", json=payload)
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def sha256_hex(content: str) -> str:
    return hashlib.sha256(content.strip().encode("utf-8")).hexdigest()


async def chunk_rows(db_engine: AsyncEngine, document_id: int) -> list[tuple[int, int, str]]:
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    async with factory() as session:
        rows = await session.execute(
            select(Chunk.id, Chunk.ordinal, Chunk.content)
            .where(Chunk.document_id == document_id)
            .order_by(Chunk.ordinal, Chunk.id)
        )
        return [(int(row[0]), int(row[1]), row[2]) for row in rows]


def counting_embed(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Record every ``embed_texts`` call while still using the real provider."""
    calls: list[list[str]] = []
    original = document_service.embed_texts

    async def fake_embed_texts(texts: list[str]) -> list[list[float]]:
        calls.append(list(texts))
        return await original(texts)

    monkeypatch.setattr(document_service, "embed_texts", fake_embed_texts)
    return calls


async def test_first_sync_adds_documents_with_metadata(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    files = [
        {
            "source_path": "docs/guide.md",
            "content": "ERR_QUOTA_EXCEEDED means the quota is exhausted.",
        },
        {"source_path": "./src\\notes.txt", "title": "Notes", "content": "Deployment notes."},
    ]
    response = await client.post("/documents/sync", json={"files": files}, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["dry_run"] is False
    assert (body["added"], body["updated"], body["skipped"], body["pruned"]) == (2, 0, 0, 0)
    assert [item["source_path"] for item in body["results"]] == ["docs/guide.md", "src/notes.txt"]
    assert all(item["action"] == "added" for item in body["results"])
    assert all(isinstance(item["document_id"], int) for item in body["results"])
    guide, notes = body["results"]
    assert guide["title"] == "docs/guide.md"
    assert guide["content_hash"] == sha256_hex("ERR_QUOTA_EXCEEDED means the quota is exhausted.")
    assert notes["title"] == "Notes"
    assert notes["source_path"] == "src/notes.txt"

    listing = await client.get("/documents", headers=headers)
    assert listing.status_code == 200
    docs = {doc["source_path"]: doc for doc in listing.json()}
    assert set(docs) == {"docs/guide.md", "src/notes.txt"}
    assert docs["docs/guide.md"]["content_hash"] == guide["content_hash"]
    assert docs["src/notes.txt"]["title"] == "Notes"

    detail = await client.get(f"/documents/{guide['document_id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["source_path"] == "docs/guide.md"

    search = await client.post(
        "/queries", json={"q": "ERR_QUOTA_EXCEEDED", "mode": "keyword"}, headers=headers
    )
    assert search.status_code == 200
    assert any("ERR_QUOTA_EXCEEDED" in item["content"] for item in search.json()["items"])


async def test_second_identical_sync_skips_with_zero_embedding(
    client: AsyncClient, db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)
    files = [
        {"source_path": "docs/a.md", "content": "Alpha body."},
        {"source_path": "docs/b.md", "content": "Beta body."},
    ]
    first = await client.post("/documents/sync", json={"files": files}, headers=headers)
    assert first.status_code == 200
    ids = [item["document_id"] for item in first.json()["results"]]
    chunks_before = [await chunk_rows(db_engine, doc_id) for doc_id in ids]

    calls = counting_embed(monkeypatch)
    second = await client.post("/documents/sync", json={"files": files}, headers=headers)
    assert second.status_code == 200
    body = second.json()
    assert (body["added"], body["updated"], body["skipped"], body["pruned"]) == (0, 0, 2, 0)
    assert [item["action"] for item in body["results"]] == ["skipped", "skipped"]
    assert [item["document_id"] for item in body["results"]] == ids
    assert calls == []
    assert [await chunk_rows(db_engine, doc_id) for doc_id in ids] == chunks_before

    listing = await client.get("/documents", headers=headers)
    assert len(listing.json()) == 2


async def test_changed_file_only_reembeds_that_document(
    client: AsyncClient, db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)
    files = [
        {"source_path": "docs/a.md", "content": "Alpha original body."},
        {"source_path": "docs/b.md", "content": "Beta original body."},
    ]
    first = await client.post("/documents/sync", json={"files": files}, headers=headers)
    assert first.status_code == 200
    ids = {item["source_path"]: item["document_id"] for item in first.json()["results"]}
    old_a = await chunk_rows(db_engine, ids["docs/a.md"])
    old_b = await chunk_rows(db_engine, ids["docs/b.md"])

    calls = counting_embed(monkeypatch)
    changed = [
        files[0],
        {"source_path": "docs/b.md", "content": "Beta rewritten body."},
    ]
    second = await client.post("/documents/sync", json={"files": changed}, headers=headers)
    assert second.status_code == 200
    body = second.json()
    assert (body["added"], body["updated"], body["skipped"], body["pruned"]) == (0, 1, 1, 0)
    assert calls == [["Beta rewritten body."]]
    by_path = {item["source_path"]: item for item in body["results"]}
    assert by_path["docs/a.md"]["action"] == "skipped"
    assert by_path["docs/b.md"]["action"] == "updated"
    assert by_path["docs/b.md"]["document_id"] == ids["docs/b.md"]
    assert by_path["docs/b.md"]["content_hash"] == sha256_hex("Beta rewritten body.")

    assert await chunk_rows(db_engine, ids["docs/a.md"]) == old_a
    new_b = await chunk_rows(db_engine, ids["docs/b.md"])
    assert new_b != old_b
    assert [row[2] for row in new_b] == ["Beta rewritten body."]

    detail = (await client.get(f"/documents/{ids['docs/b.md']}", headers=headers)).json()
    assert detail["content"] == "Beta rewritten body."
    assert detail["content_hash"] == sha256_hex("Beta rewritten body.")
    assert detail["source_path"] == "docs/b.md"


async def test_title_only_change_updates_without_embedding(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)
    files = [
        {"source_path": "docs/a.md", "title": "Old title", "content": "Stable body."},
    ]
    first = await client.post("/documents/sync", json={"files": files}, headers=headers)
    assert first.status_code == 200
    doc_id = first.json()["results"][0]["document_id"]

    async def fail_embed(texts: list[str]) -> list[list[float]]:
        raise AssertionError(f"embedding must not be called: {texts}")

    monkeypatch.setattr(document_service, "embed_texts", fail_embed)
    renamed = [
        {"source_path": "docs/a.md", "title": "New title", "content": "Stable body."},
    ]
    second = await client.post("/documents/sync", json={"files": renamed}, headers=headers)
    assert second.status_code == 200, second.text
    body = second.json()
    assert (body["added"], body["updated"], body["skipped"], body["pruned"]) == (0, 1, 0, 0)
    assert body["results"][0]["document_id"] == doc_id
    assert body["results"][0]["title"] == "New title"
    assert body["results"][0]["content_hash"] == sha256_hex("Stable body.")
    detail = (await client.get(f"/documents/{doc_id}", headers=headers)).json()
    assert detail["title"] == "New title"
    assert detail["content"] == "Stable body."

    # Omitting the title falls back to source_path, another metadata-only update.
    third = await client.post(
        "/documents/sync",
        json={"files": [{"source_path": "docs/a.md", "content": "Stable body."}]},
        headers=headers,
    )
    assert third.status_code == 200
    assert third.json()["updated"] == 1
    assert third.json()["results"][0]["title"] == "docs/a.md"


async def test_prune_removes_only_missing_synced_documents_in_target_library(
    client: AsyncClient,
) -> None:
    headers = await auth_headers(client)
    default_lib = (await client.get("/libraries", headers=headers)).json()[0]["id"]
    manual = await client.post(
        "/documents",
        json={"title": "Manual notes", "content": "MANUAL_DOC_MARKER pasted by hand."},
        headers=headers,
    )
    assert manual.status_code == 201
    manual_id = manual.json()["id"]
    assert manual.json()["source_path"] is None
    assert manual.json()["content_hash"] == sha256_hex("MANUAL_DOC_MARKER pasted by hand.")

    other_lib = await client.post("/libraries", json={"name": "Other project"}, headers=headers)
    assert other_lib.status_code == 201
    other_lib_id = other_lib.json()["id"]

    files = [
        {"source_path": "docs/keep.md", "content": "KEEP_MARKER stays."},
        {"source_path": "docs/gone.md", "content": "GONE_MARKER removed."},
    ]
    first = await client.post("/documents/sync", json={"files": files}, headers=headers)
    assert first.status_code == 200
    ids = {item["source_path"]: item["document_id"] for item in first.json()["results"]}
    other = await client.post(
        "/documents/sync",
        json={"library_id": other_lib_id, "files": [files[0], files[1]]},
        headers=headers,
    )
    assert other.status_code == 200
    assert other.json()["added"] == 2
    assert other.json()["library_id"] == other_lib_id

    before = await client.post(
        "/queries", json={"q": "GONE_MARKER", "mode": "keyword"}, headers=headers
    )
    assert any("GONE_MARKER" in item["content"] for item in before.json()["items"])

    # Without prune the missing file stays.
    no_prune = await client.post(
        "/documents/sync", json={"files": [files[0]], "prune": False}, headers=headers
    )
    assert no_prune.status_code == 200
    assert no_prune.json()["pruned"] == 0
    assert (
        await client.get(f"/documents/{ids['docs/gone.md']}", headers=headers)
    ).status_code == 200

    pruned = await client.post(
        "/documents/sync", json={"files": [files[0]], "prune": True}, headers=headers
    )
    assert pruned.status_code == 200
    body = pruned.json()
    assert (body["added"], body["updated"], body["skipped"], body["pruned"]) == (0, 0, 1, 1)
    assert [item["source_path"] for item in body["results"]] == ["docs/keep.md", "docs/gone.md"]
    pruned_item = body["results"][1]
    assert pruned_item["action"] == "pruned"
    assert pruned_item["document_id"] == ids["docs/gone.md"]
    assert pruned_item["content_hash"] == sha256_hex("GONE_MARKER removed.")
    assert body["library_id"] == default_lib

    assert (
        await client.get(f"/documents/{ids['docs/gone.md']}", headers=headers)
    ).status_code == 404
    assert (await client.get(f"/documents/{manual_id}", headers=headers)).status_code == 200
    assert (
        await client.get(f"/documents/{ids['docs/keep.md']}", headers=headers)
    ).status_code == 200

    # The other library's synced copy is untouched.
    other_docs = await client.get(
        "/documents", params={"library_id": other_lib_id}, headers=headers
    )
    assert {doc["source_path"] for doc in other_docs.json()} == {
        "docs/keep.md",
        "docs/gone.md",
    }

    after = await client.post(
        "/queries", json={"q": "GONE_MARKER", "mode": "keyword"}, headers=headers
    )
    assert all("GONE_MARKER" not in item["content"] for item in after.json()["items"])
    manual_search = await client.post(
        "/queries", json={"q": "MANUAL_DOC_MARKER", "mode": "keyword"}, headers=headers
    )
    assert any("MANUAL_DOC_MARKER" in item["content"] for item in manual_search.json()["items"])

    # Empty files + prune clears every remaining synced document, never the manual one.
    cleared = await client.post(
        "/documents/sync", json={"files": [], "prune": True}, headers=headers
    )
    assert cleared.status_code == 200
    assert cleared.json()["pruned"] == 1
    assert cleared.json()["results"][0]["source_path"] == "docs/keep.md"
    remaining = await client.get("/documents", headers=headers)
    assert [doc["id"] for doc in remaining.json()] == [manual_id]


async def test_dry_run_returns_plan_without_writing_or_embedding(
    client: AsyncClient, db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)
    files = [
        {"source_path": "docs/a.md", "content": "Alpha dry-run body."},
        {"source_path": "docs/b.md", "content": "Beta dry-run body."},
    ]
    calls = counting_embed(monkeypatch)
    planned = await client.post(
        "/documents/sync", json={"files": files, "dry_run": True}, headers=headers
    )
    assert planned.status_code == 200
    body = planned.json()
    assert body["dry_run"] is True
    assert (body["added"], body["updated"], body["skipped"], body["pruned"]) == (2, 0, 0, 0)
    assert all(item["document_id"] is None for item in body["results"])
    assert all(item["action"] == "added" for item in body["results"])
    assert calls == []
    assert (await client.get("/documents", headers=headers)).json() == []

    real = await client.post("/documents/sync", json={"files": files}, headers=headers)
    assert real.status_code == 200
    assert real.json()["added"] == 2
    ids = {item["source_path"]: item["document_id"] for item in real.json()["results"]}
    assert len(calls) > 0

    # Plan an update + a prune; nothing may change and no embedding may run.
    calls.clear()
    changed = [
        {"source_path": "docs/a.md", "content": "Alpha rewritten body."},
    ]
    preview = await client.post(
        "/documents/sync",
        json={"files": changed, "prune": True, "dry_run": True},
        headers=headers,
    )
    assert preview.status_code == 200
    preview_body = preview.json()
    assert preview_body["dry_run"] is True
    assert (
        preview_body["added"],
        preview_body["updated"],
        preview_body["skipped"],
        preview_body["pruned"],
    ) == (0, 1, 0, 1)
    assert preview_body["results"][0]["document_id"] == ids["docs/a.md"]
    assert preview_body["results"][0]["content_hash"] == sha256_hex("Alpha rewritten body.")
    assert preview_body["results"][1]["action"] == "pruned"
    assert preview_body["results"][1]["document_id"] == ids["docs/b.md"]
    assert calls == []
    assert (await client.get(f"/documents/{ids['docs/a.md']}", headers=headers)).json()[
        "content"
    ] == "Alpha dry-run body."
    assert (await client.get(f"/documents/{ids['docs/b.md']}", headers=headers)).status_code == 200
    assert [row[2] for row in await chunk_rows(db_engine, ids["docs/a.md"])] == [
        "Alpha dry-run body."
    ]

    applied = await client.post(
        "/documents/sync", json={"files": changed, "prune": True}, headers=headers
    )
    assert applied.status_code == 200
    assert (applied.json()["updated"], applied.json()["pruned"]) == (1, 1)
    assert (await client.get(f"/documents/{ids['docs/b.md']}", headers=headers)).status_code == 404


async def test_cross_user_isolation(client: AsyncClient) -> None:
    alice = await auth_headers(client, "alice@example.com")
    alice_lib = (await client.get("/libraries", headers=alice)).json()[0]["id"]
    alice_sync = await client.post(
        "/documents/sync",
        json={"files": [{"source_path": "shared.md", "content": "Alice private body."}]},
        headers=alice,
    )
    assert alice_sync.status_code == 200
    alice_doc = alice_sync.json()["results"][0]["document_id"]

    bob = await auth_headers(client, "bob@example.com")
    into_alice = await client.post(
        "/documents/sync",
        json={"library_id": alice_lib, "files": [{"source_path": "x.md", "content": "nope"}]},
        headers=bob,
    )
    assert into_alice.status_code == 404

    bob_sync = await client.post(
        "/documents/sync",
        json={"files": [{"source_path": "shared.md", "content": "Bob own body."}]},
        headers=bob,
    )
    assert bob_sync.status_code == 200
    assert bob_sync.json()["added"] == 1
    bob_doc = bob_sync.json()["results"][0]["document_id"]
    assert bob_doc != alice_doc

    # Bob pruning his library never touches Alice's document with the same path.
    bob_prune = await client.post("/documents/sync", json={"files": [], "prune": True}, headers=bob)
    assert bob_prune.status_code == 200
    assert bob_prune.json()["pruned"] == 1
    assert (await client.get(f"/documents/{bob_doc}", headers=bob)).status_code == 404
    alice_detail = await client.get(f"/documents/{alice_doc}", headers=alice)
    assert alice_detail.status_code == 200
    assert alice_detail.json()["content"] == "Alice private body."
    assert (await client.get(f"/documents/{alice_doc}", headers=bob)).status_code == 404


async def test_sync_accepts_api_key_and_rejects_revoked_or_missing_auth(
    client: AsyncClient,
) -> None:
    headers = await auth_headers(client)
    created = await client.post("/api-keys", json={"name": "sync-cli"}, headers=headers)
    assert created.status_code == 201
    key = created.json()["key"]
    key_id = created.json()["id"]

    payload = {"files": [{"source_path": "docs/a.md", "content": "Synced with an API key."}]}
    anonymous = await client.post("/documents/sync", json=payload)
    assert anonymous.status_code == 401

    synced = await client.post("/documents/sync", json=payload, headers={"X-API-Key": key})
    assert synced.status_code == 200, synced.text
    assert synced.json()["added"] == 1
    doc_id = synced.json()["results"][0]["document_id"]

    listing = await client.get("/documents", headers={"X-API-Key": key})
    assert [doc["id"] for doc in listing.json()] == [doc_id]

    bearer_key = await client.post(
        "/documents/sync",
        json=payload,
        headers={"Authorization": f"Bearer {key}"},
    )
    assert bearer_key.status_code == 200
    assert bearer_key.json()["skipped"] == 1

    revoked = await client.delete(f"/api-keys/{key_id}", headers=headers)
    assert revoked.status_code == 204
    after = await client.post("/documents/sync", json=payload, headers={"X-API-Key": key})
    assert after.status_code == 401


async def test_dimension_mismatch_returns_409_and_keeps_old_data(
    client: AsyncClient, db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)
    original = "Original body that must survive."
    first = await client.post(
        "/documents/sync",
        json={"files": [{"source_path": "docs/a.md", "content": original}]},
        headers=headers,
    )
    assert first.status_code == 200
    doc_id = first.json()["results"][0]["document_id"]
    old_chunks = await chunk_rows(db_engine, doc_id)

    # The stored column is vector(1536); make the hash provider emit 8-dim vectors instead.
    monkeypatch.setattr(settings, "embedding_dimension", 8)
    response = await client.post(
        "/documents/sync",
        json={
            "files": [
                {"source_path": "docs/a.md", "content": "Changed body that must not stick."},
                {"source_path": "docs/new.md", "content": "Brand new body that must not be added."},
            ],
            "prune": True,
        },
        headers=headers,
    )
    assert response.status_code == 409
    assert "dimension" in response.json()["detail"].lower()

    detail = (await client.get(f"/documents/{doc_id}", headers=headers)).json()
    assert detail["content"] == original
    assert detail["title"] == "docs/a.md"
    assert detail["content_hash"] == sha256_hex(original)
    assert await chunk_rows(db_engine, doc_id) == old_chunks
    listing = await client.get("/documents", headers=headers)
    assert [doc["id"] for doc in listing.json()] == [doc_id]


async def test_embedding_failure_returns_502_and_writes_nothing(
    client: AsyncClient, db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)
    first = await client.post(
        "/documents/sync",
        json={"files": [{"source_path": "docs/a.md", "content": "Stable original body."}]},
        headers=headers,
    )
    assert first.status_code == 200
    doc_id = first.json()["results"][0]["document_id"]
    old_chunks = await chunk_rows(db_engine, doc_id)

    async def failing_embed(texts: list[str]) -> list[list[float]]:
        raise EmbeddingError("upstream embedding is down")

    monkeypatch.setattr(document_service, "embed_texts", failing_embed)
    response = await client.post(
        "/documents/sync",
        json={
            "files": [
                {"source_path": "docs/a.md", "content": "Updated body that must not stick."},
                {"source_path": "docs/new.md", "content": "New file that must not appear."},
            ]
        },
        headers=headers,
    )
    assert response.status_code == 502
    assert "upstream embedding is down" in response.json()["detail"]
    detail = (await client.get(f"/documents/{doc_id}", headers=headers)).json()
    assert detail["content"] == "Stable original body."
    assert detail["content_hash"] == sha256_hex("Stable original body.")
    assert await chunk_rows(db_engine, doc_id) == old_chunks
    listing = await client.get("/documents", headers=headers)
    assert [doc["id"] for doc in listing.json()] == [doc_id]


@pytest.mark.parametrize(
    "source_path",
    [
        "/etc/passwd",
        "C:\\Windows\\notes.md",
        "C:/notes.md",
        "../secret.md",
        "docs/../../x.md",
        "//server/share/a.md",
    ],
)
async def test_sync_rejects_unsafe_source_paths(client: AsyncClient, source_path: str) -> None:
    headers = await auth_headers(client)
    response = await client.post(
        "/documents/sync",
        json={"files": [{"source_path": source_path, "content": "body"}]},
        headers=headers,
    )
    assert response.status_code == 422, response.text
    assert (await client.get("/documents", headers=headers)).json() == []


async def test_sync_rejects_duplicate_paths_after_normalization(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    response = await client.post(
        "/documents/sync",
        json={
            "files": [
                {"source_path": "docs/a.md", "content": "first"},
                {"source_path": "./docs\\a.md", "content": "second"},
            ]
        },
        headers=headers,
    )
    assert response.status_code == 422
    assert "duplicate" in response.json()["detail"].lower()
    assert (await client.get("/documents", headers=headers)).json() == []


async def test_sync_rejects_empty_and_binary_content(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    blank = await client.post(
        "/documents/sync",
        json={"files": [{"source_path": "docs/a.md", "content": "  \n\t "}]},
        headers=headers,
    )
    assert blank.status_code == 400
    binary = await client.post(
        "/documents/sync",
        json={"files": [{"source_path": "docs/a.md", "content": "abc\x00def"}]},
        headers=headers,
    )
    assert binary.status_code == 400
    assert (await client.get("/documents", headers=headers)).json() == []


async def test_sync_enforces_per_file_batch_count_and_total_limits(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)
    oversized = await client.post(
        "/documents/sync",
        json={
            "files": [
                {
                    "source_path": "docs/big.md",
                    "content": "x" * (document_service.MAX_UPLOAD_BYTES + 1),
                }
            ]
        },
        headers=headers,
    )
    assert oversized.status_code == 413

    too_many = await client.post(
        "/documents/sync",
        json={
            "files": [
                {"source_path": f"docs/{index}.md", "content": "body"}
                for index in range(document_service.MAX_SYNC_FILES + 1)
            ]
        },
        headers=headers,
    )
    assert too_many.status_code == 413

    monkeypatch.setattr(document_service, "MAX_SYNC_TOTAL_BYTES", 10)
    too_heavy = await client.post(
        "/documents/sync",
        json={
            "files": [
                {"source_path": "docs/a.md", "content": "123456"},
                {"source_path": "docs/b.md", "content": "123456"},
            ]
        },
        headers=headers,
    )
    assert too_heavy.status_code == 413
    assert (await client.get("/documents", headers=headers)).json() == []


async def test_sync_validates_schema_shape_and_library_ownership(client: AsyncClient) -> None:
    alice = await auth_headers(client, "alice@example.com")
    alice_lib = (await client.get("/libraries", headers=alice)).json()[0]["id"]
    bob = await auth_headers(client, "bob@example.com")

    foreign = await client.post(
        "/documents/sync",
        json={"library_id": alice_lib, "files": [{"source_path": "a.md", "content": "body"}]},
        headers=bob,
    )
    assert foreign.status_code == 404
    missing = await client.post(
        "/documents/sync",
        json={"library_id": 999999, "files": [{"source_path": "a.md", "content": "body"}]},
        headers=bob,
    )
    assert missing.status_code == 404

    empty_path = await client.post(
        "/documents/sync",
        json={"files": [{"source_path": "", "content": "body"}]},
        headers=bob,
    )
    assert empty_path.status_code == 422
    long_title = await client.post(
        "/documents/sync",
        json={"files": [{"source_path": "a.md", "title": "t" * 501, "content": "body"}]},
        headers=bob,
    )
    assert long_title.status_code == 422
    long_path = await client.post(
        "/documents/sync",
        json={"files": [{"source_path": "a/" + "p" * 500 + ".md", "content": "body"}]},
        headers=bob,
    )
    assert long_path.status_code == 422
    missing_content = await client.post(
        "/documents/sync", json={"files": [{"source_path": "a.md"}]}, headers=bob
    )
    assert missing_content.status_code == 422
    assert (await client.get("/documents", headers=bob)).json() == []


async def test_manual_documents_keep_null_source_path_and_track_content_hash(
    client: AsyncClient,
) -> None:
    headers = await auth_headers(client)
    created = await client.post(
        "/documents",
        json={"title": "Manual", "content": "  Manual body.  "},
        headers=headers,
    )
    assert created.status_code == 201
    body = created.json()
    assert body["source_path"] is None
    assert body["content_hash"] == sha256_hex("Manual body.")
    doc_id = body["id"]

    edited = await client.patch(
        f"/documents/{doc_id}", json={"content": "Edited manual body."}, headers=headers
    )
    assert edited.status_code == 200
    assert edited.json()["source_path"] is None
    assert edited.json()["content_hash"] == sha256_hex("Edited manual body.")

    renamed = await client.patch(f"/documents/{doc_id}", json={"title": "Renamed"}, headers=headers)
    assert renamed.status_code == 200
    assert renamed.json()["content_hash"] == sha256_hex("Edited manual body.")


async def test_patch_on_synced_document_refreshes_hash_and_keeps_source_path(
    client: AsyncClient,
) -> None:
    headers = await auth_headers(client)
    synced = await client.post(
        "/documents/sync",
        json={"files": [{"source_path": "docs/a.md", "content": "Repo version."}]},
        headers=headers,
    )
    doc_id = synced.json()["results"][0]["document_id"]
    patched = await client.patch(
        f"/documents/{doc_id}", json={"content": "Hand edited version."}, headers=headers
    )
    assert patched.status_code == 200
    assert patched.json()["source_path"] == "docs/a.md"
    assert patched.json()["content_hash"] == sha256_hex("Hand edited version.")

    # Next sync sees the repository content differs from the stored hash -> updated.
    resync = await client.post(
        "/documents/sync",
        json={"files": [{"source_path": "docs/a.md", "content": "Repo version."}]},
        headers=headers,
    )
    assert resync.status_code == 200
    assert resync.json()["updated"] == 1
    detail = (await client.get(f"/documents/{doc_id}", headers=headers)).json()
    assert detail["content"] == "Repo version."
    assert detail["content_hash"] == sha256_hex("Repo version.")


async def test_prepare_schema_backfills_sync_columns_on_legacy_table(
    db_engine: AsyncEngine,
) -> None:
    async def document_columns(conn: object) -> set[str]:
        result = await conn.execute(  # type: ignore[attr-defined]
            text(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'documents'"
            )
        )
        return {row[0] for row in result}

    async with db_engine.begin() as conn:
        await conn.execute(text("ALTER TABLE documents DROP COLUMN source_path"))
        await conn.execute(text("ALTER TABLE documents DROP COLUMN content_hash"))
        assert not {"source_path", "content_hash"} & await document_columns(conn)
        await prepare_schema(conn)
        await prepare_schema(conn)  # idempotent
        assert {"source_path", "content_hash"} <= await document_columns(conn)
        index = await conn.execute(
            text(
                "SELECT indexname FROM pg_indexes WHERE tablename = 'documents' "
                "AND indexname = 'ix_documents_library_source_path'"
            )
        )
        assert index.scalar_one_or_none() == "ix_documents_library_source_path"


async def test_prune_with_manifest_keeps_batched_files_from_earlier_requests(
    client: AsyncClient,
) -> None:
    headers = await auth_headers(client)
    seeded = await client.post(
        "/documents/sync",
        json={
            "files": [
                {"source_path": "docs/a.md", "content": "Alpha body."},
                {"source_path": "docs/b.md", "content": "Beta body."},
                {"source_path": "docs/c.md", "content": "Gamma body."},
            ]
        },
        headers=headers,
    )
    assert seeded.status_code == 200
    ids = {item["source_path"]: item["document_id"] for item in seeded.json()["results"]}
    manual = await client.post(
        "/documents", json={"title": "Manual", "content": "Manual body."}, headers=headers
    )
    assert manual.status_code == 201

    # Batch 1 uploads only docs/a.md (unchanged) without prune, like the CLI does.
    batch = await client.post(
        "/documents/sync",
        json={"files": [{"source_path": "docs/a.md", "content": "Alpha body."}], "prune": False},
        headers=headers,
    )
    assert batch.status_code == 200
    assert batch.json()["skipped"] == 1

    # Final prune request carries the whole manifest: docs/c.md is the only orphan.
    pruned = await client.post(
        "/documents/sync",
        json={
            "files": [],
            "prune": True,
            "manifest": ["./docs/a.md", "docs\\b.md"],
        },
        headers=headers,
    )
    assert pruned.status_code == 200, pruned.text
    body = pruned.json()
    assert (body["added"], body["updated"], body["skipped"], body["pruned"]) == (0, 0, 0, 1)
    assert body["results"] == [
        {
            "source_path": "docs/c.md",
            "action": "pruned",
            "document_id": ids["docs/c.md"],
            "title": "docs/c.md",
            "content_hash": sha256_hex("Gamma body."),
        }
    ]
    listing = await client.get("/documents", headers=headers)
    assert {doc["id"] for doc in listing.json()} == {
        ids["docs/a.md"],
        ids["docs/b.md"],
        manual.json()["id"],
    }

    # A manifest that keeps nothing removes every remaining synced document.
    cleared = await client.post(
        "/documents/sync", json={"files": [], "prune": True, "manifest": []}, headers=headers
    )
    assert cleared.status_code == 200
    assert cleared.json()["pruned"] == 2
    remaining = await client.get("/documents", headers=headers)
    assert [doc["id"] for doc in remaining.json()] == [manual.json()["id"]]


async def test_prune_manifest_rejects_unsafe_paths(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    seeded = await client.post(
        "/documents/sync",
        json={"files": [{"source_path": "docs/a.md", "content": "Alpha body."}]},
        headers=headers,
    )
    assert seeded.status_code == 200
    for bad in ("/etc/passwd", "../escape.md", "C:/Windows/notes.md"):
        response = await client.post(
            "/documents/sync",
            json={"files": [], "prune": True, "manifest": [bad]},
            headers=headers,
        )
        assert response.status_code == 422, (bad, response.text)
    listing = await client.get("/documents", headers=headers)
    assert len(listing.json()) == 1

    too_many = await client.post(
        "/documents/sync",
        json={"files": [], "prune": True, "manifest": [f"f{i}.md" for i in range(10001)]},
        headers=headers,
    )
    assert too_many.status_code == 422
