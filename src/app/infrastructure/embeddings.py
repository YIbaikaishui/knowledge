"""Embedding providers. ``hash`` is local/deterministic; ``openai`` is HTTP-compatible."""

from __future__ import annotations

import hashlib
import logging
import math

import httpx

from app.core.config import settings

logger = logging.getLogger("app.embeddings")


class EmbeddingError(Exception):
    """Raised when vectors cannot be produced."""


class EmbeddingDimensionMismatch(EmbeddingError):
    """Raised when the provider returns vectors of an unexpected dimension."""


def _hash_embed(text: str, dim: int) -> list[float]:
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    raw = b""
    counter = 0
    while len(raw) < dim * 4:
        raw += hashlib.sha256(digest + counter.to_bytes(4, "little")).digest()
        counter += 1
    vec = [
        (int.from_bytes(raw[i * 4 : (i + 1) * 4], "little") / 0xFFFFFFFF) * 2.0 - 1.0
        for i in range(dim)
    ]
    norm = math.sqrt(sum(x * x for x in vec))
    if norm == 0:
        return vec
    return [x / norm for x in vec]


async def _openai_embed(
    texts: list[str],
    *,
    client: httpx.AsyncClient | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[list[float]]:
    if not settings.embedding_api_key:
        raise EmbeddingError("EMBEDDING_API_KEY is required when EMBEDDING_PROVIDER=openai")
    url = settings.embedding_base_url.rstrip("/") + "/embeddings"
    headers = {"Authorization": f"Bearer {settings.embedding_api_key}"}
    payload = {"model": settings.embedding_model, "input": texts}
    try:
        if client is not None:
            response = await client.post(url, headers=headers, json=payload)
        else:
            async with httpx.AsyncClient(
                timeout=settings.embedding_timeout_seconds, transport=transport
            ) as owned:
                response = await owned.post(url, headers=headers, json=payload)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise EmbeddingError(f"embedding request failed: {exc}") from exc
    try:
        body = response.json()
    except ValueError as exc:
        raise EmbeddingError("embedding response is not valid JSON") from exc
    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, list) or len(data) != len(texts):
        raise EmbeddingError("embedding response is missing or the wrong length")
    vectors: list[list[float]] = []
    for item in sorted(data, key=lambda row: row.get("index", 0) if isinstance(row, dict) else 0):
        embedding = item.get("embedding") if isinstance(item, dict) else None
        if not isinstance(embedding, list):
            raise EmbeddingError("embedding item is not a float list")
        if len(embedding) != settings.embedding_dimension:
            raise EmbeddingDimensionMismatch(
                f"embedding dimension {len(embedding)} != EMBEDDING_DIMENSION "
                f"{settings.embedding_dimension}; set EMBEDDING_DIMENSION to the model's "
                "output size and rebuild the database schema"
            )
        vectors.append([float(x) for x in embedding])
    return vectors


async def embed_texts(
    texts: list[str],
    *,
    client: httpx.AsyncClient | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[list[float]]:
    """Embed one or more strings. Empty input returns an empty list.

    ``client`` / ``transport`` are optional injection points for the ``openai``
    provider so tests can run without touching the network.
    """
    if not texts:
        return []
    match settings.embedding_provider:
        case "hash":
            logger.debug("embedding %s texts with hash provider", len(texts))
            return [_hash_embed(text, settings.embedding_dimension) for text in texts]
        case "openai":
            logger.debug("embedding %s texts with openai provider", len(texts))
            return await _openai_embed(texts, client=client, transport=transport)
        case _:
            raise EmbeddingError(f"unknown embedding provider: {settings.embedding_provider}")


async def embed_query(text: str) -> list[float]:
    vectors = await embed_texts([text])
    return vectors[0]


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if len(left) != len(right):
        raise ValueError("vectors must have the same dimension")
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    norm_left = math.sqrt(sum(a * a for a in left))
    norm_right = math.sqrt(sum(b * b for b in right))
    if norm_left == 0 or norm_right == 0:
        return 0.0
    return dot / (norm_left * norm_right)
