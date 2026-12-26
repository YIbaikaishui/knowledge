"""Offline service-level tests for document reindex (fake repository, no database)."""

from types import SimpleNamespace

import pytest

from app.infrastructure.embeddings import EmbeddingDimensionMismatch, EmbeddingError
from app.modules.document.application import document_service
from app.modules.document.application.document_service import (
    DocumentDimensionMismatch,
    DocumentEmbedFailed,
    DocumentEmpty,
    DocumentNotFound,
    DocumentService,
)
from app.modules.document.domain.model import Chunk, Document
from app.modules.library.application.library_service import LibraryNotFound


class FakeDocumentRepository:
    """In-memory stand-in for the document repository port."""

    def __init__(self, document: Document, chunks: list[Chunk], stored_dim: int = 4) -> None:
        self.document = document
        self.chunks = chunks
        self.stored_dim = stored_dim
        self.saved: list[Chunk] = []

    async def add(self, document: Document) -> Document:
        return document

    async def get(self, document_id: int) -> Document | None:
        return self.document if document_id == self.document.id else None

    async def list_by_library(self, library_id: int) -> list[Document]:
        return [self.document] if self.document.library_id == library_id else []

    async def delete(self, document: Document) -> None:
        self.document = None  # type: ignore[assignment]

    async def list_chunks(self, document_id: int) -> list[Chunk]:
        return [chunk for chunk in self.chunks if chunk.document_id == document_id]

    async def save_chunks(self, chunks: list[Chunk]) -> None:
        self.saved = list(chunks)
        self.chunks = list(chunks)

    async def stored_embedding_dimension(self) -> int | None:
        return self.stored_dim


class FakeLibraries:
    """Owns library 1 for user 1 only."""

    async def get_owned(self, user_id: int, library_id: int) -> SimpleNamespace:
        if user_id != 1 or library_id != 1:
            raise LibraryNotFound()
        return SimpleNamespace(id=library_id, user_id=user_id)


def _build(
    *,
    chunk_contents: list[str] | None = None,
    stored_dim: int = 4,
) -> tuple[DocumentService, FakeDocumentRepository, Document]:
    contents = chunk_contents if chunk_contents is not None else ["Cats sleep.", "Sunbeams."]
    document = Document(
        id=1, library_id=1, title="Cats", content=" ".join(contents), status="ready"
    )
    chunks = [
        Chunk(
            id=index + 1,
            document_id=1,
            library_id=1,
            ordinal=index,
            content=content,
            embedding=[1.0, 0.0, 0.0, 0.0],
        )
        for index, content in enumerate(contents)
    ]
    repository = FakeDocumentRepository(document, chunks, stored_dim=stored_dim)
    return DocumentService(repository, FakeLibraries()), repository, document  # type: ignore[arg-type]


async def test_reindex_recomputes_chunk_embeddings(monkeypatch: pytest.MonkeyPatch) -> None:
    service, repository, document = _build()
    seen: list[list[str]] = []
    new_vectors = [[0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]

    async def fake_embed_texts(texts: list[str]) -> list[list[float]]:
        seen.append(list(texts))
        return new_vectors

    monkeypatch.setattr(document_service, "embed_texts", fake_embed_texts)

    result = await service.reindex(user_id=1, item_id=1)

    assert result is document
    assert seen == [["Cats sleep.", "Sunbeams."]]
    assert [chunk.embedding for chunk in repository.saved] == new_vectors
    assert [chunk.embedding for chunk in repository.chunks] == new_vectors


async def test_reindex_hides_documents_of_other_users(monkeypatch: pytest.MonkeyPatch) -> None:
    service, repository, _ = _build()

    async def fail_embed(texts: list[str]) -> list[list[float]]:
        raise AssertionError("embedding must not run for an unowned document")

    monkeypatch.setattr(document_service, "embed_texts", fail_embed)

    with pytest.raises(DocumentNotFound):
        await service.reindex(user_id=2, item_id=1)
    assert repository.saved == []


async def test_reindex_rejects_stored_dimension_mismatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, repository, _ = _build(stored_dim=8)

    async def fake_embed_texts(texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0, 0.0, 0.0] for _ in texts]

    monkeypatch.setattr(document_service, "embed_texts", fake_embed_texts)

    with pytest.raises(DocumentDimensionMismatch, match="stored vector\\(8\\)"):
        await service.reindex(user_id=1, item_id=1)
    assert repository.saved == []


async def test_reindex_maps_provider_dimension_mismatch(monkeypatch: pytest.MonkeyPatch) -> None:
    service, _, _ = _build()

    async def fake_embed_texts(texts: list[str]) -> list[list[float]]:
        raise EmbeddingDimensionMismatch("embedding dimension 3 != EMBEDDING_DIMENSION 4")

    monkeypatch.setattr(document_service, "embed_texts", fake_embed_texts)

    with pytest.raises(DocumentDimensionMismatch, match="EMBEDDING_DIMENSION"):
        await service.reindex(user_id=1, item_id=1)


async def test_reindex_maps_embedding_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    service, _, _ = _build()

    async def fake_embed_texts(texts: list[str]) -> list[list[float]]:
        raise EmbeddingError("embedding request failed")

    monkeypatch.setattr(document_service, "embed_texts", fake_embed_texts)

    with pytest.raises(DocumentEmbedFailed, match="embedding request failed"):
        await service.reindex(user_id=1, item_id=1)


async def test_reindex_without_chunks_raises_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    service, _, _ = _build(chunk_contents=[])

    with pytest.raises(DocumentEmpty):
        await service.reindex(user_id=1, item_id=1)
