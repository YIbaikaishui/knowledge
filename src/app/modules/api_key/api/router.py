"""API key HTTP router.

Management endpoints are JWT-only: a leaked API key must not be able to mint
more keys or revoke other credentials. Only the creation response carries the
plaintext key; list responses are masked.
"""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database import SessionDep
from app.modules.api_key.application.api_key_service import ApiKeyNotFound, ApiKeyService
from app.modules.api_key.application.schemas import ApiKeyCreate, ApiKeyCreated, ApiKeyRead
from app.modules.api_key.infrastructure.api_key_repository import SqlApiKeyRepository
from app.modules.user.api.deps import CurrentJwtUser

router = APIRouter(prefix="/api-keys", tags=["api-keys"])


def _service(session: AsyncSession) -> ApiKeyService:
    return ApiKeyService(SqlApiKeyRepository(session))


@router.post("", response_model=ApiKeyCreated, status_code=status.HTTP_201_CREATED)
async def create_api_key(
    data: ApiKeyCreate, session: SessionDep, current_user: CurrentJwtUser
) -> ApiKeyCreated:
    api_key, plaintext = await _service(session).create(current_user.id, data)
    read = ApiKeyRead.model_validate(api_key)
    return ApiKeyCreated(**read.model_dump(), key=plaintext)


@router.get("", response_model=list[ApiKeyRead])
async def list_api_keys(session: SessionDep, current_user: CurrentJwtUser) -> list[ApiKeyRead]:
    keys = await _service(session).list(current_user.id)
    return [ApiKeyRead.model_validate(key) for key in keys]


@router.delete("/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_api_key(key_id: int, session: SessionDep, current_user: CurrentJwtUser) -> None:
    try:
        await _service(session).revoke(current_user.id, key_id)
    except ApiKeyNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")
