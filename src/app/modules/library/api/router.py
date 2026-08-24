"""Library HTTP router."""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database import SessionDep
from app.modules.library.application.library_service import (
    LibraryNameTaken,
    LibraryNotFound,
    LibraryProtected,
    LibraryService,
)
from app.modules.library.application.schemas import LibraryCreate, LibraryRead, LibraryUpdate
from app.modules.library.domain.model import Library
from app.modules.library.infrastructure.library_repository import SqlLibraryRepository
from app.modules.user.api.deps import CurrentUser

router = APIRouter(prefix="/libraries", tags=["libraries"])


def _service(session: AsyncSession) -> LibraryService:
    return LibraryService(SqlLibraryRepository(session))


@router.get("", response_model=list[LibraryRead])
async def list_libraries(session: SessionDep, current_user: CurrentUser) -> list[Library]:
    return await _service(session).list(current_user.id)


@router.post("", response_model=LibraryRead, status_code=status.HTTP_201_CREATED)
async def create_library(
    data: LibraryCreate, session: SessionDep, current_user: CurrentUser
) -> Library:
    try:
        return await _service(session).create(current_user.id, data)
    except LibraryNameTaken:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Library name already used"
        )


@router.get("/{library_id}", response_model=LibraryRead)
async def get_library(library_id: int, session: SessionDep, current_user: CurrentUser) -> Library:
    try:
        return await _service(session).get(current_user.id, library_id)
    except LibraryNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Library not found")


@router.patch("/{library_id}", response_model=LibraryRead)
async def update_library(
    library_id: int, data: LibraryUpdate, session: SessionDep, current_user: CurrentUser
) -> Library:
    try:
        return await _service(session).update(current_user.id, library_id, data)
    except LibraryNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Library not found")
    except LibraryNameTaken:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Library name already used"
        )


@router.delete("/{library_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_library(library_id: int, session: SessionDep, current_user: CurrentUser) -> None:
    try:
        await _service(session).delete(current_user.id, library_id)
    except LibraryNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Library not found")
    except LibraryProtected:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Default library cannot be deleted"
        )
