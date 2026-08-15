from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.modules.document.model import Document
from app.modules.document.schemas import DocumentCreate, DocumentRead
from app.modules.document.service import (
    DocumentEmbedFailed,
    DocumentEmpty,
    DocumentNotFound,
    DocumentService,
)
from app.modules.user.dependencies import CurrentUser

SessionDep = Annotated[AsyncSession, Depends(get_session)]

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("", response_model=DocumentRead, status_code=status.HTTP_201_CREATED)
async def create_document(
    data: DocumentCreate, session: SessionDep, current_user: CurrentUser
) -> Document:
    try:
        return await DocumentService().create(session, current_user.id, data)
    except DocumentEmpty:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Document content is empty"
        )
    except DocumentNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Library not found")
    except DocumentEmbedFailed as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.get("", response_model=list[DocumentRead])
async def list_documents(
    session: SessionDep,
    current_user: CurrentUser,
    library_id: Annotated[int | None, Query()] = None,
) -> list[Document]:
    try:
        return await DocumentService().list(session, current_user.id, library_id)
    except DocumentNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Library not found")


@router.get("/{document_id}", response_model=DocumentRead)
async def get_document(
    document_id: int, session: SessionDep, current_user: CurrentUser
) -> Document:
    try:
        return await DocumentService().get(session, current_user.id, document_id)
    except DocumentNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: int, session: SessionDep, current_user: CurrentUser) -> None:
    try:
        await DocumentService().delete(session, current_user.id, document_id)
    except DocumentNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
