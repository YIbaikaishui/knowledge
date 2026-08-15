from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.modules.query.schemas import QueryRequest, QueryResult
from app.modules.query.service import QueryEmbedFailed, QueryLibraryNotFound, QueryService
from app.modules.user.dependencies import CurrentUser

SessionDep = Annotated[AsyncSession, Depends(get_session)]

router = APIRouter(prefix="/queries", tags=["queries"])


@router.post("", response_model=QueryResult)
async def create_query(
    data: QueryRequest, session: SessionDep, current_user: CurrentUser
) -> QueryResult:
    try:
        return await QueryService().search(session, current_user.id, data)
    except QueryLibraryNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Library not found")
    except QueryEmbedFailed as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
