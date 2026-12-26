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
from app.modules.document.application.schemas import DocumentUpdate
from app.modules.document.domain.model import Chunk, Document
from app.modules.library.application.library_service import LibraryNotFound


class FakeDocumentRepository:
    """In-memory stand-in for the document repository port."""

    def __init__(
        self,
        document: Document,
        chunks: list[Chunk],
        stored_dim: int = 4,
        documents: list[Document] | None = None,
        owner_id: int = 1,
    ) -> None:
        self.document = document
        self.chunks = chunks
        self.stored_dim = stored_dim
        self.documents = documents if documents is not None else [document]
        self.owner_id = owner_id
        self.saved: list[Chunk] = []
        self.replaced: list[Chunk] | None = None
        self.commits = 0

    async def add(self, document: Document) -> Document:
        self.document = document
        self.commits += 1
        return document

    async def get(self, document_id: int) -> Document | None:
        return next((doc for doc in self.documents if doc.id == document_id), None)

    async def list_by_library(
        self, library_id: int, *, limit: int | None = None, offset: int = 0
    ) -> list[Document]:
        owned = [doc for doc in self.documents if doc.library_id == library_id]
        if offset:
            owned = owned[offset:]
        if limit is not None:
            owned = owned[:limit]
        return owned

    async def list_by_user(self, user_id: int) -> list[Document]:
        if user_id != self.owner_id:
            return []
        return list(self.documents)

    async def delete(self, document: Document) -> None:
        self.document = None  # type: ignore[assignment]

    async def list_chunks(self, document_id: int) -> list[Chunk]:
        return [chunk for chunk in self.chunks if chunk.document_id == document_id]

    async def save_chunks(self, chunks: list[Chunk]) -> None:
        self.saved = list(chunks)
        self.chunks = list(chunks)
        self.commits += 1

    async def replace_chunks(self, document: Document, chunks: list[Chunk]) -> None:
        self.document = document
        self.chunks = list(chunks)
        self.replaced = list(chunks)
        self.commits += 1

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


async def test_update_title_only_does_not_reembed(monkeypatch: pytest.MonkeyPatch) -> None:
    service, repository, document = _build()
    original_chunks = list(repository.chunks)

    async def fail_embed(texts: list[str]) -> list[list[float]]:
        raise AssertionError("embedding must not run when only the title changes")

    monkeypatch.setattr(document_service, "embed_texts", fail_embed)

    result = await service.update(user_id=1, item_id=1, data=DocumentUpdate(title="  New title  "))

    assert result is document
    assert document.title == "New title"
    assert document.content == "Cats sleep. Sunbeams."
    assert repository.replaced is None
    assert repository.chunks == original_chunks
    assert repository.commits == 1


async def test_update_content_rechunks_and_reembeds(monkeypatch: pytest.MonkeyPatch) -> None:
    service, repository, document = _build()
    seen: list[list[str]] = []
    new_vectors = [[0.0, 1.0, 0.0, 0.0]]

    async def fake_embed_texts(texts: list[str]) -> list[list[float]]:
        seen.append(list(texts))
        return new_vectors

    monkeypatch.setattr(document_service, "embed_texts", fake_embed_texts)
    data = DocumentUpdate(title="Dogs", content="  Dogs bark loudly.  ")

    result = await service.update(user_id=1, item_id=1, data=data)

    assert result is document
    assert document.title == "Dogs"
    assert document.content == "Dogs bark loudly."
    assert seen == [["Dogs bark loudly."]]
    assert repository.replaced is not None
    assert len(repository.replaced) == 1
    [chunk] = repository.replaced
    assert chunk.document_id == 1
    assert chunk.library_id == 1
    assert chunk.ordinal == 0
    assert chunk.content == "Dogs bark loudly."
    assert chunk.embedding == [0.0, 1.0, 0.0, 0.0]
    assert [c.content for c in repository.chunks] == ["Dogs bark loudly."]


async def test_update_content_splits_long_text(monkeypatch: pytest.MonkeyPatch) -> None:
    service, repository, document = _build()
    monkeypatch.setattr(document_service.settings, "chunk_size", 4)
    monkeypatch.setattr(document_service.settings, "chunk_overlap", 1)

    async def fake_embed_texts(texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0, 0.0, 0.0] for _ in texts]

    monkeypatch.setattr(document_service, "embed_texts", fake_embed_texts)

    await service.update(user_id=1, item_id=1, data=DocumentUpdate(content="abcdefghij"))

    assert document.content == "abcdefghij"
    assert repository.replaced is not None
    assert [chunk.content for chunk in repository.replaced] == ["abcd", "defg", "ghij"]
    assert [chunk.ordinal for chunk in repository.replaced] == [0, 1, 2]


async def test_update_blank_content_raises_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    service, repository, document = _build()

    async def fail_embed(texts: list[str]) -> list[list[float]]:
        raise AssertionError("embedding must not run for blank content")

    monkeypatch.setattr(document_service, "embed_texts", fail_embed)

    with pytest.raises(DocumentEmpty):
        await service.update(user_id=1, item_id=1, data=DocumentUpdate(content="   "))
    assert document.content == "Cats sleep. Sunbeams."
    assert repository.replaced is None


async def test_update_dimension_mismatch_leaves_document_unchanged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, repository, document = _build(stored_dim=8)

    async def fake_embed_texts(texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0, 0.0, 0.0] for _ in texts]

    monkeypatch.setattr(document_service, "embed_texts", fake_embed_texts)
    original_chunks = list(repository.chunks)

    with pytest.raises(DocumentDimensionMismatch, match="stored vector\\(8\\)"):
        await service.update(
            user_id=1, item_id=1, data=DocumentUpdate(title="Changed", content="New body.")
        )

    assert document.title == "Cats"
    assert document.content == "Cats sleep. Sunbeams."
    assert repository.replaced is None
    assert repository.chunks == original_chunks


async def test_update_hides_documents_of_other_users(monkeypatch: pytest.MonkeyPatch) -> None:
    service, repository, _ = _build()

    async def fail_embed(texts: list[str]) -> list[list[float]]:
        raise AssertionError("embedding must not run for an unowned document")

    monkeypatch.setattr(document_service, "embed_texts", fail_embed)

    with pytest.raises(DocumentNotFound):
        await service.update(user_id=2, item_id=1, data=DocumentUpdate(title="Mine now"))
    assert repository.replaced is None
    assert repository.commits == 0


class TestUploadValidation:
    """Offline checks for the upload guards that run before any database work."""

    async def test_rejects_unsupported_extension(self) -> None:
        service, repository, _ = _build()
        with pytest.raises(document_service.DocumentUnsupportedFile, match="Unsupported file"):
            await service.create_from_upload(
                user_id=1, filename="report.pdf", raw=b"hello", library_id=1
            )
        assert repository.commits == 0

    async def test_rejects_non_utf8_bytes(self) -> None:
        service, repository, _ = _build()
        with pytest.raises(document_service.DocumentInvalidText, match="UTF-8"):
            await service.create_from_upload(
                user_id=1, filename="notes.txt", raw=b"\xff\xfe\x00\x01", library_id=1
            )
        assert repository.commits == 0

    async def test_rejects_oversized_file(self) -> None:
        service, repository, _ = _build()
        raw = b"a" * (document_service.MAX_UPLOAD_BYTES + 1)
        with pytest.raises(document_service.DocumentTooLarge, match="2 MB"):
            await service.create_from_upload(user_id=1, filename="big.txt", raw=raw, library_id=1)
        assert repository.commits == 0

    async def test_rejects_blank_file(self) -> None:
        service, repository, _ = _build()
        with pytest.raises(DocumentEmpty):
            await service.create_from_upload(
                user_id=1, filename="empty.md", raw=b" \n\t ", library_id=1
            )
        assert repository.commits == 0


def _build_two_documents() -> tuple[DocumentService, FakeDocumentRepository, list[Chunk]]:
    first = Document(id=1, library_id=1, title="First", content="alpha", status="ready")
    second = Document(id=2, library_id=1, title="Second", content="beta", status="ready")
    chunks = [
        Chunk(
            id=1,
            document_id=1,
            library_id=1,
            ordinal=0,
            content="alpha",
            embedding=[1.0, 0.0, 0.0, 0.0],
        ),
        Chunk(
            id=2,
            document_id=2,
            library_id=1,
            ordinal=0,
            content="beta",
            embedding=[0.0, 1.0, 0.0, 0.0],
        ),
    ]
    repository = FakeDocumentRepository(first, chunks, stored_dim=4, documents=[first, second])
    return DocumentService(repository, FakeLibraries()), repository, chunks  # type: ignore[arg-type]


async def test_reindex_all_reports_documents_and_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    service, repository, _ = _build_two_documents()
    new_vectors = [[0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]

    async def fake_embed_texts(texts: list[str]) -> list[list[float]]:
        return new_vectors[: len(texts)]

    monkeypatch.setattr(document_service, "embed_texts", fake_embed_texts)

    result = await service.reindex_all(user_id=1)

    assert result.reindexed_documents == 2
    assert result.reindexed_chunks == 2
    assert [chunk.embedding for chunk in repository.saved] == new_vectors
    assert repository.commits == 1


async def test_reindex_all_is_atomic_when_a_later_batch_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, repository, chunks = _build_two_documents()
    calls: list[list[str]] = []

    async def flaky_embed_texts(texts: list[str]) -> list[list[float]]:
        calls.append(list(texts))
        if len(calls) == 2:
            raise EmbeddingError("embedding request failed")
        return [[0.0, 0.0, 1.0, 0.0] for _ in texts]

    monkeypatch.setattr(document_service, "REINDEX_EMBED_BATCH_SIZE", 1)
    monkeypatch.setattr(document_service, "embed_texts", flaky_embed_texts)

    with pytest.raises(DocumentEmbedFailed, match="embedding request failed"):
        await service.reindex_all(user_id=1)

    assert calls == [["alpha"], ["beta"]]
    assert repository.saved == []
    assert repository.commits == 0
    assert [chunk.embedding for chunk in chunks] == [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
    ]


async def test_reindex_all_skips_documents_without_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    service, repository, chunks = _build_two_documents()
    chunks.pop()  # the second document now has no chunks

    async def fake_embed_texts(texts: list[str]) -> list[list[float]]:
        return [[0.0, 0.0, 1.0, 0.0] for _ in texts]

    monkeypatch.setattr(document_service, "embed_texts", fake_embed_texts)

    result = await service.reindex_all(user_id=1)

    assert result.reindexed_documents == 1
    assert result.reindexed_chunks == 1
    assert [chunk.id for chunk in repository.saved] == [1]


async def test_reindex_all_hides_foreign_library(monkeypatch: pytest.MonkeyPatch) -> None:
    service, repository, _ = _build_two_documents()

    async def fail_embed(texts: list[str]) -> list[list[float]]:
        raise AssertionError("embedding must not run for an unowned library")

    monkeypatch.setattr(document_service, "embed_texts", fail_embed)

    with pytest.raises(DocumentNotFound):
        await service.reindex_all(user_id=2, library_id=1)
    assert repository.saved == []


async def test_list_chunks_returns_ordered_previews_without_vectors() -> None:
    service, _, _ = _build()
    previews = await service.list_chunks(user_id=1, item_id=1)
    assert [preview.model_dump() for preview in previews] == [
        {"chunk_index": 0, "char_count": 11, "content": "Cats sleep."},
        {"chunk_index": 1, "char_count": 9, "content": "Sunbeams."},
    ]
    with pytest.raises(DocumentNotFound):
        await service.list_chunks(user_id=2, item_id=1)
