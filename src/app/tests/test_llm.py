"""Offline tests for the optional OpenAI-compatible LLM client (no network, no database)."""

import json

import httpx
import pytest

from app.core.config import settings
from app.infrastructure.llm import AnswerSource, LLMError, build_messages, generate_answer

SOURCES = [
    AnswerSource(ref=1, title="Cats", content="Cats sleep in sunbeams.", chunk_index=0),
    AnswerSource(ref=2, title="Dogs", content="Dogs bark at the moon.", chunk_index=3),
]


@pytest.fixture
def llm_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    monkeypatch.setattr(settings, "llm_model", "test-chat-model")
    monkeypatch.setattr(settings, "llm_base_url", "https://llm.test/v1")


def _completion(content: str) -> dict:
    return {"choices": [{"index": 0, "message": {"role": "assistant", "content": content}}]}


def test_build_messages_numbers_sources_for_citation() -> None:
    system, user = build_messages("Why do cats sleep?", SOURCES)
    assert system["role"] == "system"
    assert "ONLY the retrieved snippets" in system["content"]
    assert "[1]" in system["content"] and "[2]" in system["content"]
    assert user["role"] == "user"
    assert "Why do cats sleep?" in user["content"]
    assert "[1] Cats (chunk #1)\nCats sleep in sunbeams." in user["content"]
    assert "[2] Dogs (chunk #4)\nDogs bark at the moon." in user["content"]
    assert user["content"].index("[1]") < user["content"].index("[2]")


async def test_generate_answer_success_with_transport(llm_settings: None) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        payload = json.loads(request.content)
        assert payload["model"] == "test-chat-model"
        assert payload["messages"][0]["role"] == "system"
        assert "Cats sleep in sunbeams." in payload["messages"][1]["content"]
        assert payload["messages"][1]["content"].rstrip().endswith("Why do cats sleep?")
        return httpx.Response(200, json=_completion("  Cats sleep in sunbeams [1].  "))

    answer = await generate_answer(
        "Why do cats sleep?", SOURCES, transport=httpx.MockTransport(handler)
    )

    assert answer == "Cats sleep in sunbeams [1]."
    assert len(seen) == 1
    assert str(seen[0].url) == "https://llm.test/v1/chat/completions"
    assert seen[0].headers["authorization"] == "Bearer test-key"


async def test_generate_answer_success_with_injected_client(llm_settings: None) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_completion("Dogs bark [2]."))

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        answer = await generate_answer("Who barks?", SOURCES, client=client)
    assert answer == "Dogs bark [2]."


async def test_generate_answer_requires_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "llm_api_key", "")
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json=_completion("never"))

    with pytest.raises(LLMError, match="LLM_API_KEY"):
        await generate_answer("Why?", SOURCES, transport=httpx.MockTransport(handler))
    assert called is False


async def test_generate_answer_requires_sources(llm_settings: None) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request expected without sources")

    with pytest.raises(LLMError, match="no retrieved snippets"):
        await generate_answer("Why?", [], transport=httpx.MockTransport(handler))


async def test_generate_answer_http_error(llm_settings: None) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "unavailable"})

    with pytest.raises(LLMError, match="llm request failed"):
        await generate_answer("Why?", SOURCES, transport=httpx.MockTransport(handler))


async def test_generate_answer_network_error(llm_settings: None) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(LLMError, match="llm request failed"):
        await generate_answer("Why?", SOURCES, transport=httpx.MockTransport(handler))


async def test_generate_answer_invalid_json(llm_settings: None) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>oops</html>")

    with pytest.raises(LLMError, match="not valid JSON"):
        await generate_answer("Why?", SOURCES, transport=httpx.MockTransport(handler))


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"choices": []},
        {"choices": [{"message": {"content": "   "}}]},
        {"choices": [{"message": None}]},
        {"choices": ["not-a-dict"]},
    ],
)
async def test_generate_answer_rejects_malformed_completion(llm_settings: None, body: dict) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=body)

    with pytest.raises(LLMError, match="llm response"):
        await generate_answer("Why?", SOURCES, transport=httpx.MockTransport(handler))
