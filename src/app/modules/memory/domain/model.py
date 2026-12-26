"""Memory domain slice: entity."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import settings
from app.infrastructure.database import Base
from app.infrastructure.vector import EmbeddingVector


class MemoryItem(Base):
    """One layered memory owned by a single user.

    ``layer`` is one of ``raw`` (L0 verbatim note), ``fact`` (L1 atomic fact),
    ``preference`` or ``decision`` (L2 stable preference / decision). ``tags`` is
    stored as comma-separated text and exposed as ``list[str]`` by the API.
    """

    __tablename__ = "memories"
    __table_args__ = (
        Index("ix_memories_user_scope", "user_id", "scope"),
        Index("ix_memories_user_layer", "user_id", "layer"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    scope: Mapped[str] = mapped_column(String(100), default="global")
    layer: Mapped[str] = mapped_column(String(32), default="fact")
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    tags: Mapped[str] = mapped_column(String(500), default="")
    embedding: Mapped[list[float]] = mapped_column(EmbeddingVector(settings.embedding_dimension))
    source_ref: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
