"""Memory HTTP router."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database import SessionDep
from app.modules.memory.application.memory_service import (
    MemoryDimensionMismatch,
    MemoryEmbedFailed,
    MemoryEmpty,
    MemoryNotFound,
    MemoryService,
)
from app.modules.memory.application.schemas import (
    DEFAULT_LIST_LIMIT,
    MAX_LIST_LIMIT,
    MemoryCreate,
    MemoryLayer,
    MemoryRead,
    MemorySearchRequest,
    MemorySearchResult,
    MemoryUpdate,
)
from app.modules.memory.domain.model import MemoryItem
from app.modules.memory.infrastructure.memory_repository import SqlMemoryRepository
from app.modules.user.api.deps import CurrentUser

router = APIRouter(prefix="/memories", tags=["memories"])


def _service(session: AsyncSession) -> MemoryService:
    return MemoryService.from_repository(SqlMemoryRepository(session))


@router.post("", response_model=MemoryRead, status_code=status.HTTP_201_CREATED)
async def create_memory(
    data: MemoryCreate, session: SessionDep, current_user: CurrentUser
) -> MemoryItem:
    try:
        return await _service(session).create(current_user.id, data)
    except MemoryEmpty:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Memory content is empty"
        )
    except MemoryDimensionMismatch as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except MemoryEmbedFailed as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.get("", response_model=list[MemoryRead])
async def list_memories(
    session: SessionDep,
    current_user: CurrentUser,
    scope: Annotated[str | None, Query(description="Exact scope filter, e.g. a project name")] = (
        None
    ),
    layer: Annotated[MemoryLayer | None, Query(description="Exact layer filter")] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIST_LIMIT)] = DEFAULT_LIST_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[MemoryItem]:
    return await _service(session).list(
        current_user.id, scope=scope, layer=layer, limit=limit, offset=offset
    )


@router.post("/search", response_model=MemorySearchResult)
async def search_memories(
    data: MemorySearchRequest, session: SessionDep, current_user: CurrentUser
) -> MemorySearchResult:
    try:
        return await _service(session).search(current_user.id, data)
    except MemoryEmbedFailed as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.get("/{memory_id}", response_model=MemoryRead)
async def get_memory(memory_id: int, session: SessionDep, current_user: CurrentUser) -> MemoryItem:
    try:
        return await _service(session).get(current_user.id, memory_id)
    except MemoryNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")


@router.patch("/{memory_id}", response_model=MemoryRead)
async def update_memory(
    memory_id: int, data: MemoryUpdate, session: SessionDep, current_user: CurrentUser
) -> MemoryItem:
    try:
        return await _service(session).update(current_user.id, memory_id, data)
    except MemoryNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")
    except MemoryEmpty:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Memory content is empty"
        )
    except MemoryDimensionMismatch as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except MemoryEmbedFailed as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(memory_id: int, session: SessionDep, current_user: CurrentUser) -> None:
    try:
        await _service(session).delete(current_user.id, memory_id)
    except MemoryNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")
