"""Document HTTP router."""

from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database import SessionDep
from app.modules.document.application.document_service import (
    MAX_UPLOAD_BYTES,
    DocumentDimensionMismatch,
    DocumentEmbedFailed,
    DocumentEmpty,
    DocumentInvalidSourcePath,
    DocumentInvalidText,
    DocumentNotFound,
    DocumentService,
    DocumentSyncTooLarge,
    DocumentTitleTooLong,
    DocumentTooLarge,
    DocumentUnsupportedFile,
)
from app.modules.document.application.schemas import (
    ChunkPreview,
    DocumentCreate,
    DocumentRead,
    DocumentSyncRequest,
    DocumentSyncResult,
    DocumentUpdate,
    ReindexResult,
)
from app.modules.document.domain.model import Document
from app.modules.document.infrastructure.document_repository import SqlDocumentRepository
from app.modules.library.infrastructure.library_repository import SqlLibraryRepository
from app.modules.user.api.deps import CurrentUser

router = APIRouter(prefix="/documents", tags=["documents"])


def _service(session: AsyncSession) -> DocumentService:
    return DocumentService.from_repositories(
        SqlDocumentRepository(session), SqlLibraryRepository(session)
    )


@router.post("", response_model=DocumentRead, status_code=status.HTTP_201_CREATED)
async def create_document(
    data: DocumentCreate, session: SessionDep, current_user: CurrentUser
) -> Document:
    try:
        return await _service(session).create(current_user.id, data)
    except DocumentEmpty:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Document content is empty"
        )
    except DocumentNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Library not found")
    except DocumentDimensionMismatch as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except DocumentEmbedFailed as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.post("/upload", response_model=DocumentRead, status_code=status.HTTP_201_CREATED)
async def upload_document(
    session: SessionDep,
    current_user: CurrentUser,
    file: Annotated[
        UploadFile,
        File(description="UTF-8 text file (.txt, .md, .markdown, .json, .csv), up to 2 MB"),
    ],
    title: Annotated[str | None, Form(description="Optional title; defaults to the file stem")] = (
        None
    ),
    library_id: Annotated[int | None, Form(description="Omit to use the default library")] = None,
) -> Document:
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    await file.close()
    try:
        return await _service(session).create_from_upload(
            current_user.id,
            filename=file.filename,
            raw=raw,
            title=title,
            library_id=library_id,
        )
    except DocumentUnsupportedFile as exc:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=str(exc)
        ) from exc
    except DocumentTooLarge as exc:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=str(exc)) from exc
    except DocumentInvalidText as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except DocumentTitleTooLong as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc
    except DocumentEmpty:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="File has no text content"
        )
    except DocumentNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Library not found")
    except DocumentDimensionMismatch as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except DocumentEmbedFailed as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.post("/sync", response_model=DocumentSyncResult)
async def sync_documents(
    data: DocumentSyncRequest, session: SessionDep, current_user: CurrentUser
) -> DocumentSyncResult:
    try:
        return await _service(session).sync(current_user.id, data)
    except DocumentInvalidSourcePath as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc
    except DocumentEmpty:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="File has no text content"
        )
    except DocumentInvalidText as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except DocumentSyncTooLarge as exc:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=str(exc)) from exc
    except DocumentNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Library not found")
    except DocumentDimensionMismatch as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except DocumentEmbedFailed as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.post("/reindex", response_model=ReindexResult)
async def reindex_all_documents(
    session: SessionDep,
    current_user: CurrentUser,
    library_id: Annotated[
        int | None, Query(description="Limit to one owned library; omit to reindex all libraries")
    ] = None,
) -> ReindexResult:
    try:
        return await _service(session).reindex_all(current_user.id, library_id)
    except DocumentNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Library not found")
    except DocumentDimensionMismatch as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except DocumentEmbedFailed as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.get("", response_model=list[DocumentRead])
async def list_documents(
    session: SessionDep,
    current_user: CurrentUser,
    library_id: Annotated[int | None, Query()] = None,
    limit: Annotated[
        int | None,
        Query(ge=1, le=500, description="Page size; omit to use the default of 100"),
    ] = None,
    offset: Annotated[int, Query(ge=0, description="Number of documents to skip")] = 0,
) -> list[Document]:
    try:
        return await _service(session).list(current_user.id, library_id, limit=limit, offset=offset)
    except DocumentNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Library not found")


@router.get("/{document_id}", response_model=DocumentRead)
async def get_document(
    document_id: int, session: SessionDep, current_user: CurrentUser
) -> Document:
    try:
        return await _service(session).get(current_user.id, document_id)
    except DocumentNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")


@router.get("/{document_id}/chunks", response_model=list[ChunkPreview])
async def list_document_chunks(
    document_id: int, session: SessionDep, current_user: CurrentUser
) -> list[ChunkPreview]:
    try:
        return await _service(session).list_chunks(current_user.id, document_id)
    except DocumentNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")


@router.patch("/{document_id}", response_model=DocumentRead)
async def update_document(
    document_id: int, data: DocumentUpdate, session: SessionDep, current_user: CurrentUser
) -> Document:
    try:
        return await _service(session).update(current_user.id, document_id, data)
    except DocumentNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    except DocumentEmpty:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Document content is empty"
        )
    except DocumentDimensionMismatch as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except DocumentEmbedFailed as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.post("/{document_id}/reindex", response_model=DocumentRead)
async def reindex_document(
    document_id: int, session: SessionDep, current_user: CurrentUser
) -> Document:
    try:
        return await _service(session).reindex(current_user.id, document_id)
    except DocumentNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    except DocumentEmpty:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Document has no chunks to reindex"
        )
    except DocumentDimensionMismatch as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except DocumentEmbedFailed as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: int, session: SessionDep, current_user: CurrentUser) -> None:
    try:
        await _service(session).delete(current_user.id, document_id)
    except DocumentNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
