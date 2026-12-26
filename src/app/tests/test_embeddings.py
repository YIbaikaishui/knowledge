"""Offline tests for embedding providers (no network, no database)."""

import json

import httpx
import pytest

from app.core.config import settings
from app.infrastructure.embeddings import (
    EmbeddingDimensionMismatch,
    EmbeddingError,
    cosine_similarity,
    embed_query,
    embed_texts,
)


@pytest.fixture
def openai_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "embedding_provider", "openai")
    monkeypatch.setattr(settings, "embedding_api_key", "test-key")
    monkeypatch.setattr(settings, "embedding_base_url", "https://embeddings.test/v1")
    monkeypatch.setattr(settings, "embedding_model", "test-model")
    monkeypatch.setattr(settings, "embedding_dimension", 4)


async def test_openai_embed_success_with_transport(openai_settings: None) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert json.loads(request.content) == {"model": "test-model", "input": ["hello", "world"]}
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": 1, "embedding": [0.0, 1.0, 0.0, 0.0]},
                    {"index": 0, "embedding": [1.0, 0.0, 0.0, 0.0]},
                ]
            },
        )

    vectors = await embed_texts(["hello", "world"], transport=httpx.MockTransport(handler))
    assert vectors == [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]]
    assert len(seen) == 1
    assert str(seen[0].url) == "https://embeddings.test/v1/embeddings"
    assert seen[0].headers["authorization"] == "Bearer test-key"


async def test_openai_embed_success_with_injected_client(openai_settings: None) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.5, 0.5, 0.5, 0.5]}]})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        vectors = await embed_texts(["only"], client=client)
    assert vectors == [[0.5, 0.5, 0.5, 0.5]]


async def test_openai_embed_requires_api_key(
    openai_settings: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "embedding_api_key", "")
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"data": []})

    with pytest.raises(EmbeddingError, match="EMBEDDING_API_KEY"):
        await embed_texts(["hello"], transport=httpx.MockTransport(handler))
    assert called is False


async def test_openai_embed_dimension_mismatch(openai_settings: None) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.1, 0.2, 0.3]}]})

    with pytest.raises(EmbeddingDimensionMismatch, match="dimension 3 != EMBEDDING_DIMENSION 4"):
        await embed_texts(["hello"], transport=httpx.MockTransport(handler))


async def test_openai_embed_http_error(openai_settings: None) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "unavailable"})

    with pytest.raises(EmbeddingError, match="embedding request failed"):
        await embed_texts(["hello"], transport=httpx.MockTransport(handler))


async def test_openai_embed_network_error(openai_settings: None) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(EmbeddingError, match="embedding request failed"):
        await embed_texts(["hello"], transport=httpx.MockTransport(handler))


async def test_openai_embed_wrong_length(openai_settings: None) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0, 0.0, 0.0, 0.0]}]})

    with pytest.raises(EmbeddingError, match="wrong length"):
        await embed_texts(["a", "b"], transport=httpx.MockTransport(handler))


async def test_openai_embed_invalid_json(openai_settings: None) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>oops</html>")

    with pytest.raises(EmbeddingError, match="not valid JSON"):
        await embed_texts(["a"], transport=httpx.MockTransport(handler))


async def test_openai_embed_empty_input_skips_request(openai_settings: None) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request expected for empty input")

    assert await embed_texts([], transport=httpx.MockTransport(handler)) == []


async def test_hash_provider_is_deterministic_and_normalized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "embedding_provider", "hash")
    monkeypatch.setattr(settings, "embedding_dimension", 16)
    first = await embed_query("hello world")
    second = await embed_query("hello world")
    assert first == second
    assert len(first) == 16
    assert cosine_similarity(first, second) == pytest.approx(1.0)


async def test_unknown_provider_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "embedding_provider", "bogus")
    with pytest.raises(EmbeddingError, match="unknown embedding provider"):
        await embed_texts(["hello"])
