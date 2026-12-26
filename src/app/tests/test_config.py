"""Offline checks for embedding configuration self-validation and /health."""

import pytest

from app.core.config import Settings, settings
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
    monkeypatch.setattr(settings, "llm_api_key", "")
    monkeypatch.setattr(settings, "llm_model", "gpt-4o-mini")
    assert health() == {
        "status": "ok",
        "embedding_provider": "hash",
        "embedding_model": "text-embedding-3-small",
        "embedding_dimension": 1536,
        "llm_configured": False,
        "llm_model": None,
    }


def test_health_reports_llm_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "embedding_provider", "hash")
    monkeypatch.setattr(settings, "embedding_model", "text-embedding-3-small")
    monkeypatch.setattr(settings, "embedding_dimension", 1536)
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    monkeypatch.setattr(settings, "llm_model", "test-chat-model")
    monkeypatch.setattr(settings, "llm_base_url", "https://llm.test/v1")
    assert health() == {
        "status": "ok",
        "embedding_provider": "hash",
        "embedding_model": "text-embedding-3-small",
        "embedding_dimension": 1536,
        "llm_configured": True,
        "llm_model": "test-chat-model",
    }


def test_llm_settings_default_to_unconfigured_without_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "llm_api_key", "llm_model"):
        monkeypatch.delenv(name, raising=False)
    fresh = Settings(_env_file=None)  # type: ignore[call-arg]
    assert fresh.llm_api_key == ""
    assert fresh.llm_model
    assert fresh.llm_base_url.startswith("https://")
    assert fresh.llm_configured is False
    # No LLM key is required for startup; embedding readiness stays the only hard check.
    fresh.embedding_provider = "hash"
    fresh.embedding_api_key = ""
    fresh.ensure_embedding_ready()


def test_llm_configured_requires_key_and_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "llm_api_key", "   ")
    monkeypatch.setattr(settings, "llm_model", "test-chat-model")
    assert settings.llm_configured is False
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    monkeypatch.setattr(settings, "llm_model", "   ")
    assert settings.llm_configured is False
    monkeypatch.setattr(settings, "llm_model", "test-chat-model")
    assert settings.llm_configured is True
