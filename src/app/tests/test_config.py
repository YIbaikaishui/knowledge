"""Offline checks for embedding configuration self-validation and /health."""

import pytest

from app.core.config import settings
from app.main import app, health, lifespan


def test_embedding_config_accepts_hash_without_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "embedding_provider", "hash")
    monkeypatch.setattr(settings, "embedding_api_key", "")
    settings.ensure_embedding_ready()


def test_embedding_config_rejects_openai_without_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "embedding_provider", "openai")
    monkeypatch.setattr(settings, "embedding_api_key", "")
    with pytest.raises(ValueError, match="EMBEDDING_API_KEY"):
        settings.ensure_embedding_ready()


def test_embedding_config_rejects_openai_with_blank_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "embedding_provider", "openai")
    monkeypatch.setattr(settings, "embedding_api_key", "   ")
    with pytest.raises(ValueError, match="EMBEDDING_API_KEY"):
        settings.ensure_embedding_ready()


def test_embedding_config_accepts_openai_with_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "embedding_provider", "openai")
    monkeypatch.setattr(settings, "embedding_api_key", "test-key")
    settings.ensure_embedding_ready()


async def test_lifespan_fails_fast_when_openai_key_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "embedding_provider", "openai")
    monkeypatch.setattr(settings, "embedding_api_key", "")
    with pytest.raises(ValueError, match="EMBEDDING_API_KEY"):
        async with lifespan(app):
            pass


def test_health_reports_embedding_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "embedding_provider", "hash")
    monkeypatch.setattr(settings, "embedding_model", "text-embedding-3-small")
    monkeypatch.setattr(settings, "embedding_dimension", 1536)
    assert health() == {
        "status": "ok",
        "embedding_provider": "hash",
        "embedding_model": "text-embedding-3-small",
        "embedding_dimension": 1536,
    }
