import importlib
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.database import engine, init_db
from app.modules import modules


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    await init_db()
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
