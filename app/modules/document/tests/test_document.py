from httpx import AsyncClient

from app.modules import modules
from app.modules.document.chunking import split_text
from app.modules.document.router import router

PASSWORD = "supersecret123"


async def auth_headers(client: AsyncClient, email: str = "alice@example.com") -> dict[str, str]:
    payload = {"email": email, "password": PASSWORD}
    await client.post("/auth/register", json=payload)
    login = await client.post("/auth/login", json=payload)
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_module_registered() -> None:
    assert modules["document"] == "app.modules.document"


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
