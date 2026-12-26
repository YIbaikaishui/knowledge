"""Query HTTP router."""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database import SessionDep
from app.modules.library.infrastructure.library_repository import SqlLibraryRepository
from app.modules.query.application.query_service import (
    QueryEmbedFailed,
    QueryLibraryNotFound,
    QueryLLMFailed,
    QueryService,
)
from app.modules.query.application.schemas import (
    AskRequest,
    AskResult,
    QueryRequest,
    QueryResult,
)
from app.modules.query.infrastructure.chunk_repository import SqlChunkRepository
from app.modules.user.api.deps import CurrentUser

router = APIRouter(prefix="/queries", tags=["queries"])


def _service(session: AsyncSession) -> QueryService:
    return QueryService.from_repositories(
        SqlChunkRepository(session), SqlLibraryRepository(session)
    )


@router.post("", response_model=QueryResult)
async def create_query(
    data: QueryRequest, session: SessionDep, current_user: CurrentUser
) -> QueryResult:
    try:
        return await _service(session).search(current_user.id, data)
    except QueryLibraryNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Library not found")
    except QueryEmbedFailed as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.post("/ask", response_model=AskResult)
async def ask_question(
    data: AskRequest, session: SessionDep, current_user: CurrentUser
) -> AskResult:
    try:
        return await _service(session).ask(current_user.id, data)
    except QueryLibraryNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Library not found")
    except (QueryEmbedFailed, QueryLLMFailed) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
