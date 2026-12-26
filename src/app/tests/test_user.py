import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import settings
from app.modules.user.api.router import router

PASSWORD = "supersecret123"
REGISTER = {"email": "alice@example.com", "password": PASSWORD}


async def register_user(client: AsyncClient, email: str) -> dict:
    payload = {"email": email, "password": PASSWORD}
    response = await client.post("/auth/register", json=payload)
    assert response.status_code == 201
    return response.json()


async def auth_headers(client: AsyncClient, email: str = "alice@example.com") -> dict[str, str]:
    await client.post("/auth/register", json={"email": email, "password": PASSWORD})
    login = await client.post("/auth/login", json={"email": email, "password": PASSWORD})
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_router_prefix() -> None:
    assert router.prefix == "/users"


async def test_db_available(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as conn:
        result = await conn.execute(text("SELECT 1"))
        assert result.scalar_one() == 1


async def test_health(client: AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "embedding_provider": settings.embedding_provider,
        "embedding_model": settings.embedding_model,
        "embedding_dimension": settings.embedding_dimension,
        "llm_configured": settings.llm_configured,
        "llm_model": (settings.llm_model.strip() or None) if settings.llm_configured else None,
    }


async def test_create_user_requires_auth(client: AsyncClient) -> None:
    response = await client.post("/users", json=REGISTER)
    assert response.status_code == 401


async def test_create_user_endpoint_is_disabled(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    response = await client.post("/users", json=REGISTER, headers=headers)
    assert response.status_code == 403
    assert "/auth/register" in response.json()["detail"]


async def test_get_own_user(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    me = await client.get("/auth/me", headers=headers)
    assert me.status_code == 200
    own_id = me.json()["id"]

    fetched = await client.get(f"/users/{own_id}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["email"] == "alice@example.com"


async def test_list_returns_only_current_user(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    await register_user(client, "bob@example.com")

    response = await client.get("/users", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert [user["email"] for user in body] == ["alice@example.com"]


async def test_duplicate_registration_conflict(client: AsyncClient) -> None:
    payload = {"email": "carol@example.com", "password": PASSWORD}
    first = await client.post("/auth/register", json=payload)
    assert first.status_code == 201
    second = await client.post("/auth/register", json=payload)
    assert second.status_code == 409


async def test_get_missing_user_404(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    response = await client.get("/users/999999", headers=headers)
    assert response.status_code == 404


async def test_update_and_delete_own_account(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    me = await client.get("/auth/me", headers=headers)
    own_id = me.json()["id"]

    updated = await client.patch(
        f"/users/{own_id}",
        json={"is_active": False, "email": "alice2@example.com"},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["is_active"] is False
    assert updated.json()["email"] == "alice2@example.com"

    deleted = await client.delete(f"/users/{own_id}", headers=headers)
    assert deleted.status_code == 204

    # The token now points at a deleted account, so the caller is no longer authenticated.
    gone = await client.get(f"/users/{own_id}", headers=headers)
    assert gone.status_code == 401


async def test_cross_user_get_patch_delete_forbidden(client: AsyncClient) -> None:
    alice = await auth_headers(client, "alice@example.com")
    bob = await register_user(client, "bob@example.com")
    bob_id = bob["id"]
    bob_headers = await auth_headers(client, "bob@example.com")

    fetched = await client.get(f"/users/{bob_id}", headers=alice)
    assert fetched.status_code == 403

    patched = await client.patch(
        f"/users/{bob_id}", json={"email": "hijacked@example.com"}, headers=alice
    )
    assert patched.status_code == 403

    deleted = await client.delete(f"/users/{bob_id}", headers=alice)
    assert deleted.status_code == 403

    # Bob's account is untouched and still reachable by Bob.
    still_there = await client.get(f"/users/{bob_id}", headers=bob_headers)
    assert still_there.status_code == 200
    assert still_there.json()["email"] == "bob@example.com"


async def test_password_never_returned(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    response = await client.get("/users", headers=headers)
    assert response.status_code == 200
    assert len(response.json()) == 1
    assert all("password" not in user for user in response.json())


@pytest.mark.skip(reason="Example: pagination endpoints added once business logic grows")
async def test_placeholder() -> None: ...
