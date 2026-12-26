import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import settings
from app.modules.user.api.router import router

REGISTER = {"email": "alice@example.com", "password": "supersecret123"}


async def auth_headers(client: AsyncClient) -> dict[str, str]:
    await client.post("/auth/register", json=REGISTER)
    login = await client.post("/auth/login", json=REGISTER)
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
    }


async def test_create_user_requires_auth(client: AsyncClient) -> None:
    response = await client.post("/users", json=REGISTER)
    assert response.status_code == 401


async def test_create_and_get_user(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    response = await client.post(
        "/users", json={"email": "bob@example.com", "password": "supersecret123"}, headers=headers
    )
    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "bob@example.com"
    assert body["is_active"] is True

    fetched = await client.get(f"/users/{body['id']}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["email"] == "bob@example.com"


async def test_duplicate_email_conflict(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    await client.post(
        "/users", json={"email": "carol@example.com", "password": "supersecret123"}, headers=headers
    )
    response = await client.post(
        "/users", json={"email": "carol@example.com", "password": "supersecret123"}, headers=headers
    )
    assert response.status_code == 409


async def test_get_missing_user_404(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    response = await client.get("/users/999999", headers=headers)
    assert response.status_code == 404


async def test_update_and_delete_user(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    created = await client.post(
        "/users", json={"email": "dave@example.com", "password": "supersecret123"}, headers=headers
    )
    user_id = created.json()["id"]

    updated = await client.patch(f"/users/{user_id}", json={"is_active": False}, headers=headers)
    assert updated.status_code == 200
    assert updated.json()["is_active"] is False

    deleted = await client.delete(f"/users/{user_id}", headers=headers)
    assert deleted.status_code == 204

    gone = await client.get(f"/users/{user_id}", headers=headers)
    assert gone.status_code == 404


async def test_password_never_returned(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    response = await client.get("/users", headers=headers)
    assert response.status_code == 200
    assert all("password" not in user for user in response.json())


@pytest.mark.skip(reason="Example: pagination endpoints added once business logic grows")
async def test_placeholder() -> None: ...
