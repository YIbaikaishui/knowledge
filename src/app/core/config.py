from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings, loaded from environment / .env."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://knowledge:knowledge@localhost:5432/knowledge"

    jwt_secret: str = "change-me-please-32-bytes-or-more-randomly"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24 * 7

    # hash: deterministic local vectors (tests / first run). openai: OpenAI-compatible API.
    embedding_provider: Literal["hash", "openai"] = "hash"
    embedding_api_key: str = ""
    embedding_base_url: str = "https://api.openai.com/v1"
    embedding_model: str = "text-embedding-3-small"
    embedding_dimension: int = 1536
    embedding_timeout_seconds: float = 30.0

    # Optional OpenAI-compatible chat model for grounded answers. No key: retrieval-only mode.
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: float = 60.0

    chunk_size: int = 500
    chunk_overlap: int = 50

    @property
    def llm_configured(self) -> bool:
        """True when a chat model endpoint is fully configured; never validated at startup."""
        return bool(
            self.llm_api_key.strip() and self.llm_model.strip() and self.llm_base_url.strip()
        )

    def ensure_embedding_ready(self) -> None:
        """Fail fast when the embedding configuration cannot serve requests."""
        if self.embedding_provider == "openai" and not self.embedding_api_key.strip():
            raise ValueError(
                "EMBEDDING_API_KEY is required when EMBEDDING_PROVIDER=openai; "
                "set EMBEDDING_API_KEY in .env or switch EMBEDDING_PROVIDER=hash (demo mode)."
            )


settings = Settings()
