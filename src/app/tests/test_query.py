from httpx import AsyncClient

from app.modules.query.api.router import router

PASSWORD = "supersecret123"


async def auth_headers(client: AsyncClient, email: str = "alice@example.com") -> dict[str, str]:
    payload = {"email": email, "password": PASSWORD}
    await client.post("/auth/register", json=payload)
    login = await client.post("/auth/login", json=payload)
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_router_prefix() -> None:
    assert router.prefix == "/queries"


async def test_retrieve_matching_chunk(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    unique = "The purple mango telescope inverted quietly."
    ingested = await client.post(
        "/documents",
        json={"title": "Odd note", "content": unique},
        headers=headers,
    )
    assert ingested.status_code == 201
    await client.post(
        "/documents",
        json={"title": "Other", "content": "Ordinary cooking instructions for rice."},
        headers=headers,
    )
    # Vector mode keeps ``score`` as cosine similarity; the default hybrid mode returns RRF.
    response = await client.post(
        "/queries", json={"q": unique, "top_k": 3, "mode": "vector"}, headers=headers
    )
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "vector"
    assert body["items"]
    assert body["items"][0]["content"] == unique
    assert body["items"][0]["document_title"] == "Odd note"
    assert body["items"][0]["score"] > 0.99


async def test_query_does_not_leak_other_users_chunks(client: AsyncClient) -> None:
    alice = await auth_headers(client, "alice@example.com")
    secret = "Alice-only constellation mapping notes."
    await client.post("/documents", json={"title": "Private", "content": secret}, headers=alice)
    bob = await auth_headers(client, "bob@example.com")
    response = await client.post("/queries", json={"q": secret}, headers=bob)
    assert response.status_code == 200
    assert response.json()["items"] == []


async def test_query_requires_auth(client: AsyncClient) -> None:
    response = await client.post("/queries", json={"q": "hello"})
    assert response.status_code == 401
