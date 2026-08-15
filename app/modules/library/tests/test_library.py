from httpx import AsyncClient

from app.modules import modules
from app.modules.library.router import router

PASSWORD = "supersecret123"


async def auth_headers(client: AsyncClient, email: str = "alice@example.com") -> dict[str, str]:
    payload = {"email": email, "password": PASSWORD}
    await client.post("/auth/register", json=payload)
    login = await client.post("/auth/login", json=payload)
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_module_registered() -> None:
    assert modules["library"] == "app.modules.library"


def test_router_prefix() -> None:
    assert router.prefix == "/libraries"


async def test_list_creates_default_library(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    response = await client.get("/libraries", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["name"] == "Default"
    assert body[0]["is_default"] is True


async def test_create_and_get_library(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    created = await client.post("/libraries", json={"name": "Notes"}, headers=headers)
    assert created.status_code == 201
    library_id = created.json()["id"]
    fetched = await client.get(f"/libraries/{library_id}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "Notes"
    assert fetched.json()["is_default"] is False


async def test_duplicate_name_conflict(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    await client.post("/libraries", json={"name": "Notes"}, headers=headers)
    again = await client.post("/libraries", json={"name": "Notes"}, headers=headers)
    assert again.status_code == 409


async def test_cannot_delete_default_library(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    listing = await client.get("/libraries", headers=headers)
    default_id = listing.json()[0]["id"]
    response = await client.delete(f"/libraries/{default_id}", headers=headers)
    assert response.status_code == 409


async def test_library_is_isolated_per_user(client: AsyncClient) -> None:
    alice = await auth_headers(client, "alice@example.com")
    created = await client.post("/libraries", json={"name": "Secret"}, headers=alice)
    library_id = created.json()["id"]
    bob = await auth_headers(client, "bob@example.com")
    response = await client.get(f"/libraries/{library_id}", headers=bob)
    assert response.status_code == 404
