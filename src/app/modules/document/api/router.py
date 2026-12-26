"""Document HTTP router."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database import SessionDep
from app.modules.document.application.document_service import (
    DocumentDimensionMismatch,
    DocumentEmbedFailed,
    DocumentEmpty,
    DocumentNotFound,
    DocumentService,
)
from app.modules.document.application.schemas import DocumentCreate, DocumentRead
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


@router.get("", response_model=list[DocumentRead])
async def list_documents(
    session: SessionDep,
    current_user: CurrentUser,
    library_id: Annotated[int | None, Query()] = None,
) -> list[Document]:
    try:
        return await _service(session).list(current_user.id, library_id)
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
