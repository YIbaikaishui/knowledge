import importlib
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.database import Base, engine
from app.modules import modules


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


app = FastAPI(title="Knowledge API", version="0.1.0", lifespan=lifespan)
# --- fastgen: auto-mount (do not remove) ---
for _import_path in modules.values():
    _module = importlib.import_module(_import_path)
    app.include_router(_module.router)
# --- fastgen: end auto-mount ---


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
