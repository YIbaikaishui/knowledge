"""DB-backed tests for POST /queries/ask (LLM answers are mocked via httpx.MockTransport)."""

import json

import httpx
import pytest
from httpx import AsyncClient

from app.core.config import settings
from app.infrastructure.llm import generate_answer as real_generate_answer
from app.modules.query.application import query_service

PASSWORD = "supersecret123"


@pytest.fixture(autouse=True)
def _no_ambient_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep answers deterministic even when the local .env configures an LLM."""
    monkeypatch.setattr(settings, "llm_api_key", "")
    monkeypatch.setattr(settings, "llm_model", "gpt-4o-mini")
    monkeypatch.setattr(settings, "llm_base_url", "https://api.openai.com/v1")


@pytest.fixture
def llm_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    monkeypatch.setattr(settings, "llm_model", "test-chat-model")
    monkeypatch.setattr(settings, "llm_base_url", "https://llm.test/v1")


async def auth_headers(client: AsyncClient, email: str = "alice@example.com") -> dict[str, str]:
    payload = {"email": email, "password": PASSWORD}
    await client.post("/auth/register", json=payload)
    login = await client.post("/auth/login", json=payload)
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


async def ingest(client: AsyncClient, headers: dict[str, str], title: str, content: str) -> int:
    response = await client.post(
        "/documents", json={"title": title, "content": content}, headers=headers
    )
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


async def test_ask_without_llm_key_degrades_to_retrieval_only(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)
    unique = "The purple mango telescope inverted quietly."
    document_id = await ingest(client, headers, "Odd note", unique)

    async def fail_generate(*args: object, **kwargs: object) -> str:
        raise AssertionError("the LLM must not be called without LLM_API_KEY")

    monkeypatch.setattr(query_service, "generate_answer", fail_generate)

    response = await client.post("/queries/ask", json={"q": unique, "top_k": 3}, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "retrieval_only"
    assert body["answer"] is None
    assert body["citations"] == []
    assert "LLM_API_KEY" in body["notice"]
    assert body["library_id"] > 0
    assert body["hits"]
    assert body["hits"][0]["document_id"] == document_id
    assert body["hits"][0]["content"] == unique
    assert body["hits"][0]["document_title"] == "Odd note"


async def test_ask_with_llm_synthesizes_answer_with_citations(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, llm_enabled: None
) -> None:
    headers = await auth_headers(client)
    cats = "Cats sleep in sunbeams all afternoon."
    dogs = "Dogs bark at the moon every night."
    cats_id = await ingest(client, headers, "Cats", cats)
    dogs_id = await ingest(client, headers, "Dogs", dogs)

    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        payload = json.loads(request.content)
        assert payload["model"] == "test-chat-model"
        user_message = payload["messages"][1]["content"]
        assert "[1] Cats (chunk #1)\nCats sleep in sunbeams all afternoon." in user_message
        assert "[2] Dogs (chunk #1)\nDogs bark at the moon every night." in user_message
        assert user_message.rstrip().endswith(f"Question: {cats}")
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"role": "assistant", "content": "They love sunbeams [1]."}}
                ]
            },
        )

    def patched(question: str, sources: object, **kwargs: object) -> object:
        return real_generate_answer(
            question,
            sources,
            transport=httpx.MockTransport(handler),  # type: ignore[arg-type]
        )

    monkeypatch.setattr(query_service, "generate_answer", patched)

    response = await client.post("/queries/ask", json={"q": cats, "top_k": 5}, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "llm"
    assert body["answer"] == "They love sunbeams [1]."
    assert body["notice"] is None
    assert len(body["hits"]) == 2
    assert body["hits"][0]["document_id"] == cats_id
    assert body["hits"][0]["document_title"] == "Cats"

    citations = body["citations"]
    assert len(citations) == len(body["hits"])
    assert [item["ref"] for item in citations] == [1, 2]
    assert {item["document_id"] for item in citations} == {cats_id, dogs_id}
    first = citations[0]
    assert set(first) == {"ref", "document_id", "title", "chunk_index", "score"}
    assert first["title"] == "Cats"
    assert first["chunk_index"] == 0
    assert first["score"] == pytest.approx(body["hits"][0]["score"])

    assert len(seen) == 1
    assert str(seen[0].url) == "https://llm.test/v1/chat/completions"
    assert seen[0].headers["authorization"] == "Bearer test-key"


async def test_ask_respects_top_k_for_hits_and_citations(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, llm_enabled: None
) -> None:
    headers = await auth_headers(client)
    await ingest(client, headers, "Cats", "Cats sleep in sunbeams.")
    await ingest(client, headers, "Dogs", "Dogs bark at the moon.")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "Only one source [1]."}}]}
        )

    def patched(question: str, sources: object, **kwargs: object) -> object:
        return real_generate_answer(
            question,
            sources,
            transport=httpx.MockTransport(handler),  # type: ignore[arg-type]
        )

    monkeypatch.setattr(query_service, "generate_answer", patched)

    response = await client.post(
        "/queries/ask", json={"q": "Cats sleep in sunbeams.", "top_k": 1}, headers=headers
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body["hits"]) == 1
    assert len(body["citations"]) == 1
    assert body["citations"][0]["ref"] == 1


async def test_ask_no_hits_short_circuits_before_llm(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, llm_enabled: None
) -> None:
    headers = await auth_headers(client)

    async def fail_generate(*args: object, **kwargs: object) -> str:
        raise AssertionError("the LLM must not be called when retrieval finds nothing")

    monkeypatch.setattr(query_service, "generate_answer", fail_generate)

    response = await client.post("/queries/ask", json={"q": "anything at all"}, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "retrieval_only"
    assert body["answer"] is None
    assert body["hits"] == []
    assert body["citations"] == []
    assert body["notice"]
    assert "未在知识库中检索到" in body["notice"]


async def test_ask_llm_http_error_returns_502(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, llm_enabled: None
) -> None:
    headers = await auth_headers(client)
    await ingest(client, headers, "Cats", "Cats sleep in sunbeams.")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "model overloaded"})

    def patched(question: str, sources: object, **kwargs: object) -> object:
        return real_generate_answer(
            question,
            sources,
            transport=httpx.MockTransport(handler),  # type: ignore[arg-type]
        )

    monkeypatch.setattr(query_service, "generate_answer", patched)

    response = await client.post(
        "/queries/ask", json={"q": "Cats sleep in sunbeams."}, headers=headers
    )
    assert response.status_code == 502
    assert "llm request failed" in response.json()["detail"]


async def test_ask_requires_auth(client: AsyncClient) -> None:
    response = await client.post("/queries/ask", json={"q": "hello"})
    assert response.status_code == 401


async def test_ask_rejects_foreign_or_missing_library(client: AsyncClient) -> None:
    alice = await auth_headers(client, "alice@example.com")
    await ingest(client, alice, "Private", "Alice-only constellation notes.")
    libraries = await client.get("/libraries", headers=alice)
    alice_library = libraries.json()[0]["id"]

    bob = await auth_headers(client, "bob@example.com")
    foreign = await client.post(
        "/queries/ask", json={"q": "constellation", "library_id": alice_library}, headers=bob
    )
    assert foreign.status_code == 404

    missing = await client.post(
        "/queries/ask", json={"q": "constellation", "library_id": 999999}, headers=alice
    )
    assert missing.status_code == 404


@pytest.mark.parametrize(
    "payload",
    [{"q": ""}, {"q": "   "}, {"q": "ok", "top_k": 0}, {"q": "ok", "top_k": 51}],
)
async def test_ask_validates_payload(client: AsyncClient, payload: dict) -> None:
    headers = await auth_headers(client)
    response = await client.post("/queries/ask", json=payload, headers=headers)
    assert response.status_code == 422
