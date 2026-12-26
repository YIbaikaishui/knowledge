from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import settings
from app.infrastructure.database import engine, init_db
from app.modules.api_key.api.router import router as api_key_router
from app.modules.auth.api.router import router as auth_router
from app.modules.document.api.router import router as document_router
from app.modules.library.api.router import router as library_router
from app.modules.memory.api.router import router as memory_router
from app.modules.query.api.router import router as query_router
from app.modules.user.api.router import router as user_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    settings.ensure_embedding_ready()
    await init_db()
    yield
    await engine.dispose()


app = FastAPI(title="Knowledge API", version="0.1.0", lifespan=lifespan)

app.include_router(auth_router)
app.include_router(user_router)
app.include_router(library_router)
app.include_router(document_router)
app.include_router(query_router)
app.include_router(api_key_router)
app.include_router(memory_router)


@app.get("/health")
def health() -> dict[str, str | int | bool | None]:
    llm_configured = settings.llm_configured
    return {
        "status": "ok",
        "embedding_provider": settings.embedding_provider,
        "embedding_model": settings.embedding_model,
        "embedding_dimension": settings.embedding_dimension,
        "llm_configured": llm_configured,
        "llm_model": (settings.llm_model.strip() or None) if llm_configured else None,
    }
