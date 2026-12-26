"""DB-backed tests for API key management and API-key authentication."""

import hashlib
from datetime import datetime

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.modules.api_key.api.router import router
from app.modules.api_key.domain.model import ApiKey

PASSWORD = "supersecret123"


async def auth_headers(client: AsyncClient, email: str = "alice@example.com") -> dict[str, str]:
    payload = {"email": email, "password": PASSWORD}
    await client.post("/auth/register", json=payload)
    login = await client.post("/auth/login", json=payload)
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


async def create_key(
    client: AsyncClient, headers: dict[str, str], name: str = "Claude Code"
) -> dict:
    response = await client.post("/api-keys", json={"name": name}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_router_prefix() -> None:
    assert router.prefix == "/api-keys"


async def test_create_returns_plaintext_once_and_list_is_masked(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    created = await create_key(client, headers, "Claude Code")

    key = created["key"]
    assert key.startswith("kb_")
    assert len(key) > 32
    assert created["key_prefix"] == key[:8]
    assert created["name"] == "Claude Code"
    assert created["last_used_at"] is None
    assert created["revoked_at"] is None
    assert datetime.fromisoformat(created["created_at"])
    assert set(created) == {
        "id",
        "name",
        "key_prefix",
        "key",
        "last_used_at",
        "revoked_at",
        "created_at",
    }

    listing = await client.get("/api-keys", headers=headers)
    assert listing.status_code == 200
    items = listing.json()
    assert len(items) == 1
    assert set(items[0]) == {
        "id",
        "name",
        "key_prefix",
        "last_used_at",
        "revoked_at",
        "created_at",
    }
    assert items[0]["key_prefix"] == key[:8]
    assert key not in listing.text
    assert "key_hash" not in listing.text


async def test_database_stores_only_sha256_digest(
    client: AsyncClient, db_engine: AsyncEngine
) -> None:
    headers = await auth_headers(client)
    created = await create_key(client, headers)
    key = created["key"]

    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    async with factory() as session:
        rows = list(await session.scalars(select(ApiKey)))
    assert len(rows) == 1
    row = rows[0]
    assert row.key_hash == hashlib.sha256(key.encode("utf-8")).hexdigest()
    assert len(row.key_hash) == 64
    assert key not in row.key_hash
    assert row.key_prefix == key[:8]


async def test_api_key_grants_access_to_libraries_documents_and_queries(
    client: AsyncClient,
) -> None:
    alice = await auth_headers(client, "alice@example.com")
    created = await create_key(client, alice)
    key = created["key"]
    unique = "ERR_QUOTA_EXCEEDED happens when the gateway quota is exhausted."
    seeded = await client.post(
        "/documents", json={"title": "Quota", "content": unique}, headers=alice
    )
    assert seeded.status_code == 201

    bearer = {"Authorization": f"Bearer {key}"}
    header = {"X-API-Key": key}

    for auth in (bearer, header):
        libraries = await client.get("/libraries", headers=auth)
        assert libraries.status_code == 200, libraries.text
        assert [item["name"] for item in libraries.json()] == ["Default"]

        documents = await client.get("/documents", headers=auth)
        assert documents.status_code == 200, documents.text
        assert [item["id"] for item in documents.json()] == [seeded.json()["id"]]

        search = await client.post("/queries", json={"q": unique, "top_k": 3}, headers=auth)
        assert search.status_code == 200, search.text
        assert search.json()["items"][0]["content"] == unique

        keyword = await client.post(
            "/queries", json={"q": "ERR_QUOTA_EXCEEDED", "mode": "keyword"}, headers=auth
        )
        assert keyword.status_code == 200, keyword.text
        assert keyword.json()["items"][0]["document_id"] == seeded.json()["id"]

        ask = await client.post("/queries/ask", json={"q": unique, "mode": "keyword"}, headers=auth)
        assert ask.status_code == 200, ask.text
        assert ask.json()["hits"]

    # The key acts as its owner: documents created through it belong to Alice.
    created_doc = await client.post(
        "/documents",
        json={"title": "Via key", "content": "created through api key"},
        headers=header,
    )
    assert created_doc.status_code == 201, created_doc.text
    me = await client.get("/auth/me", headers=header)
    assert me.status_code == 200
    assert me.json()["email"] == "alice@example.com"
    alice_docs = await client.get("/documents", headers=alice)
    assert {item["title"] for item in alice_docs.json()} == {"Quota", "Via key"}


async def test_api_key_is_isolated_to_key_owner(client: AsyncClient) -> None:
    alice = await auth_headers(client, "alice@example.com")
    alice_library = (await client.get("/libraries", headers=alice)).json()[0]["id"]
    await client.post(
        "/documents",
        json={"title": "Private", "content": "Alice-only constellation mapping notes."},
        headers=alice,
    )

    bob = await auth_headers(client, "bob@example.com")
    bob_key = (await create_key(client, bob, "Bob's script"))["key"]
    bob_auth = {"X-API-Key": bob_key}

    libraries = await client.get("/libraries", headers=bob_auth)
    assert libraries.status_code == 200
    assert [item["id"] for item in libraries.json()] != [alice_library]
    assert (await client.get("/documents", headers=bob_auth)).json() == []
    for mode in ("hybrid", "vector", "keyword"):
        response = await client.post(
            "/queries", json={"q": "constellation", "mode": mode}, headers=bob_auth
        )
        assert response.status_code == 200
        assert response.json()["items"] == []
    foreign = await client.post(
        "/queries",
        json={"q": "constellation", "library_id": alice_library},
        headers=bob_auth,
    )
    assert foreign.status_code == 404
    foreign_delete = await client.delete(f"/libraries/{alice_library}", headers=bob_auth)
    assert foreign_delete.status_code == 404

    # And Alice's key cannot see Bob's data either.
    alice_key = (await create_key(client, alice, "Alice's script"))["key"]
    await client.post(
        "/documents",
        json={"title": "Bob private", "content": "Bob-only secret notes."},
        headers=bob_auth,
    )
    alice_docs = await client.get("/documents", headers={"X-API-Key": alice_key})
    assert alice_docs.status_code == 200
    assert [item["title"] for item in alice_docs.json()] == ["Private"]


async def test_last_used_at_is_stamped_after_api_key_request(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    created = await create_key(client, headers)
    assert created["last_used_at"] is None

    used = await client.get("/libraries", headers={"X-API-Key": created["key"]})
    assert used.status_code == 200

    listing = await client.get("/api-keys", headers=headers)
    assert listing.status_code == 200
    last_used_at = listing.json()[0]["last_used_at"]
    assert last_used_at is not None
    assert datetime.fromisoformat(last_used_at)


async def test_revoked_key_is_rejected_immediately(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    created = await create_key(client, headers)
    key = created["key"]
    assert (await client.get("/libraries", headers={"X-API-Key": key})).status_code == 200

    revoked = await client.delete(f"/api-keys/{created['id']}", headers=headers)
    assert revoked.status_code == 204

    for auth in ({"X-API-Key": key}, {"Authorization": f"Bearer {key}"}):
        libraries = await client.get("/libraries", headers=auth)
        assert libraries.status_code == 401
        queries = await client.post("/queries", json={"q": "hello"}, headers=auth)
        assert queries.status_code == 401

    listing = await client.get("/api-keys", headers=headers)
    assert listing.status_code == 200
    assert listing.json() == []

    # Revoking again is idempotent; revoking a missing id is 404.
    assert (await client.delete(f"/api-keys/{created['id']}", headers=headers)).status_code == 204
    assert (await client.delete("/api-keys/999999", headers=headers)).status_code == 404


async def test_cannot_revoke_another_users_key(client: AsyncClient) -> None:
    alice = await auth_headers(client, "alice@example.com")
    alice_key = await create_key(client, alice)
    bob = await auth_headers(client, "bob@example.com")

    response = await client.delete(f"/api-keys/{alice_key['id']}", headers=bob)
    assert response.status_code == 404
    assert (await client.get("/api-keys", headers=bob)).json() == []

    # Alice's key is untouched.
    assert (
        await client.get("/libraries", headers={"X-API-Key": alice_key["key"]})
    ).status_code == 200


async def test_jwt_and_api_key_coexist_and_keys_are_listed_per_user(
    client: AsyncClient,
) -> None:
    alice = await auth_headers(client, "alice@example.com")
    first = await create_key(client, alice, "First")
    second = await create_key(client, alice, "Second")
    bob = await auth_headers(client, "bob@example.com")
    await create_key(client, bob, "Bob key")

    listing = await client.get("/api-keys", headers=alice)
    assert listing.status_code == 200
    assert [item["name"] for item in listing.json()] == ["Second", "First"]
    assert {item["id"] for item in listing.json()} == {first["id"], second["id"]}

    # The JWT keeps working alongside an active API key.
    assert (await client.get("/libraries", headers=alice)).status_code == 200
    assert (
        await client.get("/libraries", headers={"Authorization": f"Bearer {second['key']}"})
    ).status_code == 200
    assert (
        await client.post("/documents", json={"title": "JWT", "content": "jwt body"}, headers=alice)
    ).status_code == 201


async def test_api_keys_cannot_manage_api_keys(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    created = await create_key(client, headers)
    key = created["key"]

    for auth in ({"X-API-Key": key}, {"Authorization": f"Bearer {key}"}):
        assert (await client.get("/api-keys", headers=auth)).status_code == 401
        assert (
            await client.post("/api-keys", json={"name": "escalate"}, headers=auth)
        ).status_code == 401
        assert (await client.delete(f"/api-keys/{created['id']}", headers=auth)).status_code == 401

    # The key is still valid for data endpoints and was not revoked.
    assert (await client.get("/libraries", headers={"X-API-Key": key})).status_code == 200


async def test_invalid_api_keys_are_rejected(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    for auth in (
        {"X-API-Key": "kb_not_a_real_key"},
        {"X-API-Key": "garbage"},
        {"Authorization": "Bearer kb_not_a_real_key"},
        {"Authorization": "Bearer not_a_jwt_or_key"},
    ):
        response = await client.get("/libraries", headers=auth)
        assert response.status_code == 401
        assert response.headers.get("www-authenticate") == "Bearer"

    # An explicit but invalid X-API-Key never falls back to a valid JWT.
    mixed = await client.get("/libraries", headers={**headers, "X-API-Key": "kb_wrong"})
    assert mixed.status_code == 401


async def test_api_key_endpoints_require_auth_and_validate_name(client: AsyncClient) -> None:
    assert (await client.get("/api-keys")).status_code == 401
    assert (await client.post("/api-keys", json={"name": "x"})).status_code == 401
    assert (await client.delete("/api-keys/1")).status_code == 401

    headers = await auth_headers(client)
    for payload in ({}, {"name": ""}, {"name": "   "}, {"name": "x" * 101}, {"name": 123}):
        response = await client.post("/api-keys", json=payload, headers=headers)
        assert response.status_code == 422

    trimmed = await client.post("/api-keys", json={"name": "  Claude Code  "}, headers=headers)
    assert trimmed.status_code == 201
    assert trimmed.json()["name"] == "Claude Code"
