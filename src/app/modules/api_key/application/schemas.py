"""API key DTOs."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ApiKeyCreate(BaseModel):
    """Payload for creating an API key."""

    name: str = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("name must not be blank")
        return stripped


class ApiKeyRead(BaseModel):
    """Masked API key representation: never contains the plaintext key or its hash."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    key_prefix: str
    last_used_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime


class ApiKeyCreated(ApiKeyRead):
    """Creation response: the only place the full plaintext ``key`` is ever returned."""

    key: str
