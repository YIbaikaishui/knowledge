"""Library domain slice: entity and repository port."""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.database import Base

if TYPE_CHECKING:
    from app.modules.document.domain.model import Document


class Library(Base):
    """Named document collection owned by one user."""

    __tablename__ = "libraries"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_libraries_user_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    documents: Mapped[list["Document"]] = relationship(
        "Document",
        back_populates="library",
        cascade="all, delete-orphan",
    )
