from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.modules import modules
from app.modules.auth.router import router

REGISTER = {"email": "alice@example.com", "password": "supersecret123"}


def test_module_registered() -> None:
    assert modules["auth"] == "app.modules.auth"


def test_router_prefix() -> None:
    assert router.prefix == "/auth"


async def test_db_available(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as conn:
        result = await conn.execute(text("SELECT 1"))
        assert result.scalar_one() == 1


async def test_health(client: AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_register_and_login_flow(client: AsyncClient) -> None:
    register = await client.post("/auth/register", json=REGISTER)
    assert register.status_code == 201
    assert register.json()["email"] == "alice@example.com"
    assert "password" not in register.json()

    login = await client.post("/auth/login", json=REGISTER)
    assert login.status_code == 200
    token = login.json()
    assert token["token_type"] == "bearer"
    assert token["access_token"]


async def test_register_duplicate_email(client: AsyncClient) -> None:
    await client.post("/auth/register", json=REGISTER)
    response = await client.post("/auth/register", json=REGISTER)
    assert response.status_code == 409


async def test_login_wrong_password(client: AsyncClient) -> None:
    await client.post("/auth/register", json=REGISTER)
    response = await client.post(
        "/auth/login", json={"email": "alice@example.com", "password": "wrongpassword"}
    )
    assert response.status_code == 401


async def test_login_unknown_user(client: AsyncClient) -> None:
    response = await client.post(
        "/auth/login", json={"email": "nobody@example.com", "password": "whatever123"}
    )
    assert response.status_code == 401


async def test_me_requires_token(client: AsyncClient) -> None:
    response = await client.get("/auth/me")
    assert response.status_code == 401


async def test_me_with_valid_token(client: AsyncClient) -> None:
    await client.post("/auth/register", json=REGISTER)
    login = await client.post("/auth/login", json=REGISTER)
    token = login.json()["access_token"]

    response = await client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["email"] == "alice@example.com"


async def test_me_with_invalid_token(client: AsyncClient) -> None:
    response = await client.get("/auth/me", headers={"Authorization": "Bearer not-a-real-token"})
    assert response.status_code == 401
