# AGENTS.md

## Repo layout

Three top-level parts, all part of one "knowledge" app:

- `app/` — FastAPI backend (Python 3.11, async SQLAlchemy, SQLite by default).
- `web/` — Vue 3 + Vite + Tailwind 4 + shadcn-vue frontend (pnpm).
- `package/` — `fastgen-cli`, a nest-cli-style FastAPI module scaffolder. It is installed as a **local editable dependency** (`[tool.uv.sources]` in root `pyproject.toml`), so edits there affect the app immediately, and this repo both consumes and ships it.

## Commands (use `make`, see Makefile)

- `make dev` — backend (`uv run uvicorn app.main:app --reload --port 8000`) + frontend dev servers together.
- `make api` / `make web` — either server individually.
- `make setup` — `pnpm --dir web install` + `uv sync`.
- `make lint` / `make format` — ruff on `app/` **only**; `package/` is not covered. Lint the package separately: `uv run ruff check src` from `package/`.
- `make typecheck` — `vue-tsc -b` (frontend only).
- `make build` — frontend build.

## Git & version control

- **Never commit, push, or open PRs to GitHub on your own initiative.** Only do so when the user explicitly asks you to commit/push.
- `package/` is its own nested git repo; the workspace root is a separate git repo. Target the correct repo before any git operation.
- Don't modify git config, skip hooks, or force-push unless the user explicitly asks.

## Backend conventions

- Use `uv` for all Python tooling (`.python-version` = 3.11, `[dependency-groups].dev` holds ruff). Don't add `pip`-installed deps.
- ruff: `line-length = 100`, `B008` ignored (FastAPI's idiomatic `Depends()` in defaults).
- No migration tooling. Tables are created at startup via `Base.metadata.create_all` (lifespan in `app/main.py`) against SQLite (`sqlite+aiosqlite:///./app.db`). Schema changes require deleting `app.db`; don't expect `ALTER TABLE` to happen.
- Settings load from `.env` / env vars via pydantic-settings (`app/core/config.py`); all fields have working defaults.

### Module structure (fastgen)

- `app/modules/__init__.py` is an **auto-maintained registry** — do not hand-edit. Scaffold new modules with `uv run fastgen make module <name>` (run from repo root; `uv run fastgen list` shows registered modules).
- `app/core/` is generated only when missing/empty and is never overwritten, even with `--force`.
- Every module: `model.py` (SQLAlchemy `Mapped[...]` on `app.core.database.Base`), `schemas.py` (pydantic), `service.py` (business logic raising module-specific exceptions), `router.py` (FastAPI, `prefix="/<plural>"`).
- Router pattern: `SessionDep = Annotated[AsyncSession, Depends(get_session)]`; exceptions are caught and mapped to `HTTPException` in the router, not raised as HTTP errors from services (see `app/modules/user/router.py`).

## Frontend conventions

- Vite dev server proxies `/api` → `http://localhost:8000`; keep frontend calling relative `/api` paths.
- `VITE_API_BASE_URL` (default `/api`) configures the shared axios instance in `web/src/lib/http.ts`.
- `web/.env` is gitignored; only `.env.example` is committed — copy it to `.env` locally if needed.
- shadcn-vue components live in `web/src/components/ui/` and use reka-ui; `@` aliases `web/src`.
