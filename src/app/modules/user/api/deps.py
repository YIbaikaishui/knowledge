"""Shared auth dependencies: current-user resolution from a JWT or an API key.

``get_current_user`` accepts, in priority order:

1. ``X-API-Key: kb_...`` header -> API key lookup (SHA-256 digest, not revoked);
2. ``Authorization: Bearer kb_...`` -> same API key lookup;
3. ``Authorization: Bearer <JWT>`` -> JWT ``sub`` claim.

``get_jwt_user`` only accepts a JWT; API key management uses it so a leaked key
cannot create or revoke keys.
"""

from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import APIKeyHeader, OAuth2PasswordBearer

from app.core.security import API_KEY_PREFIX, decode_access_token
from app.infrastructure.database import SessionDep
from app.modules.api_key.application.api_key_service import ApiKeyService
from app.modules.api_key.infrastructure.api_key_repository import SqlApiKeyRepository
from app.modules.user.domain.model import User

# auto_error=False so a missing bearer token can fall through to the API key header.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login", auto_error=False)
api_key_header_scheme = APIKeyHeader(name="X-API-Key", auto_error=False)


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def _user_from_jwt(session: SessionDep, token: str) -> User:
    subject = decode_access_token(token)
    if subject is None:
        raise _unauthorized("Invalid or expired token")
    try:
        user_id = int(subject)
    except ValueError:
        raise _unauthorized("Invalid or expired token") from None
    user = await session.get(User, user_id)
    if user is None:
        raise _unauthorized("User not found")
    return user


async def _user_from_api_key(session: SessionDep, raw_key: str) -> User:
    api_key = await ApiKeyService(SqlApiKeyRepository(session)).authenticate(raw_key)
    if api_key is None:
        raise _unauthorized("Invalid or revoked API key")
    user = await session.get(User, api_key.user_id)
    if user is None:
        raise _unauthorized("User not found")
    return user


async def get_jwt_user(session: SessionDep, token: str | None = Depends(oauth2_scheme)) -> User:
    """Resolve the caller from a JWT bearer token only (API keys are rejected)."""
    if not token:
        raise _unauthorized("Not authenticated")
    return await _user_from_jwt(session, token)


async def get_current_user(
    session: SessionDep,
    bearer_token: str | None = Depends(oauth2_scheme),
    header_api_key: str | None = Depends(api_key_header_scheme),
) -> User:
    """Resolve the caller from an API key (header or ``kb_`` bearer) or a JWT."""
    api_key = (header_api_key or "").strip()
    if api_key:
        # An explicit X-API-Key header wins; an invalid key never falls back to JWT.
        return await _user_from_api_key(session, api_key)
    token = (bearer_token or "").strip()
    if not token:
        raise _unauthorized("Not authenticated")
    if token.startswith(API_KEY_PREFIX):
        return await _user_from_api_key(session, token)
    return await _user_from_jwt(session, token)


CurrentUser = Annotated[User, Depends(get_current_user)]
CurrentJwtUser = Annotated[User, Depends(get_jwt_user)]
