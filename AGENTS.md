# AGENTS.md

## Repo layout

Three top-level parts, one "knowledge" app:

- `app/` — FastAPI backend (Python 3.11, async SQLAlchemy, **PostgreSQL + pgvector**).
- `web/` — Vue 3 + Vite 8 + Tailwind 4 + shadcn-vue frontend (pnpm).
- `package/` — `fastgen-cli` (v0.6.0), a nest-cli-style FastAPI module scaffolder. Installed as a **local editable dependency** (`[tool.uv.sources]` in root `pyproject.toml`). It is a **git submodule** (`.gitmodules` → `https://github.com/YIbaikaishui/fastgen-cli.git`); on a fresh clone the directory is empty and `uv sync` fails until the submodule is initialized. This repo both consumes and ships it.

There is no root `README.md` (`pyproject.toml` still names one).

## Setup

```bash
git submodule update --init   # required first
make setup                    # .env + docker Postgres + pnpm install + uv sync (official PyPI)
```

If `uv sync` says the package is not a Python project, the submodule is not initialized.

`make env` uses plain `python` (does not `uv sync`). `make sync` / `make dev` pass `--default-index https://pypi.org/simple` and set `UV_DEFAULT_INDEX` so a user-level tuna/tsinghua mirror (or `UV_DEFAULT_INDEX` in the environment) cannot 403 wheels.

`make db` starts Postgres via Docker Compose when `docker` is on PATH. If Docker is missing, it uses whatever is already listening on `:5432` (install pgvector, then create database `knowledge`).

## Commands

| Task | Command |
| --- | --- |
| Install + start both | `make start` (starts Postgres first) |
| API + web together | `make dev` (API `:8000`, web `:5173`) |
| API only | `make api` |
| Web only | `make web` |
| Copy env templates | `make env` |
| Postgres + pgvector | `make db` (Docker, or a local server on `:5432`; no SQLite) |
| Frontend build | `make build` / `pnpm --dir web build` |
| Backend lint | `make lint` / `uv run ruff check app` |
| Backend format | `make format` / `uv run ruff format app` |
| Frontend typecheck | `make typecheck` / `pnpm --dir web exec vue-tsc -b` |
| App tests | `make test` / `uv run pytest` |
| Package tests | `cd package && uv run pytest` |
| Package lint | `cd package && uv run ruff check src` |
| List modules | `uv run fastgen list` |
| Scaffold a module | `uv run fastgen make module <name>` (from **repo root**) |

`make lint` / `make format` cover `app/` only.

## Git & version control

- **Never commit, push, or open PRs on your own initiative.** Only when the user explicitly asks.
- Two git repos: workspace root, and `package/` (the submodule). Target the correct one. `git` inside an **uninitialized** `package/` silently walks up to the root repo.
- Don't modify git config, skip hooks, or force-push unless the user explicitly asks.
- Don't commit `.env`, `*.db`, `.venv`, or secrets. `web/.env` is gitignored; `web/.env.example` is the committed template.

## Backend conventions

- Use `uv` for all Python tooling (`.python-version` = 3.11). Dev tools (ruff, pytest, httpx) live in `[dependency-groups].dev`. Don't add `pip`-installed deps.
- ruff: `line-length = 100`, `B008` ignored (FastAPI's idiomatic `Depends()` in defaults).
- **No Alembic in this app.** Tables are created at startup via `prepare_schema` / `Base.metadata.create_all` against PostgreSQL (`postgresql+asyncpg://knowledge:knowledge@localhost:5432/knowledge`). Enable pgvector with `CREATE EXTENSION vector` and an HNSW index in `init_db()`. Schema resets: drop the Docker volume (`docker compose down -v`) or the `knowledge` database; don't expect `ALTER TABLE`. `uv run fastgen init alembic` can add migrations, but do not introduce them unless asked.
- `sqlmodel` is in root dependencies; **models use SQLAlchemy `Mapped[...]` on `app.core.database.Base`**, not SQLModel. Match that.
- Settings: pydantic-settings in `app/core/config.py` (`.env` / env vars). Copy root `.env.example` locally. Default `DATABASE_URL` is Postgres; there is **no SQLite** (aiosqlite is not a dependency).
- Passwords: `pwdlib` argon2 via `app/core/security.py`. JWTs: PyJWT HS256, `sub` is the user id as a string.
- Auth dependency: `CurrentUser` in `app/modules/user/dependencies.py` (`OAuth2PasswordBearer`, `tokenUrl="/auth/login"`). Login itself is a **JSON** body (`email` + `password`), not OAuth2 form data — Swagger's password-flow "Authorize" will not match the real login endpoint.
- No CORS middleware. FastAPI has **no `/api` prefix**; routes are `/health`, `/auth`, `/users`, `/libraries`, `/documents`, `/queries`.

### HTTP surface

| Method | Path | Auth |
| --- | --- | --- |
| GET | `/health` | public |
| POST | `/auth/register` | public |
| POST | `/auth/login` | public → `{ access_token, token_type }` |
| GET | `/auth/me` | Bearer |
| CRUD | `/users`, `/users/{id}` | Bearer (`CurrentUser`) |
| GET/POST/PATCH/DELETE | `/libraries` | Bearer |
| POST/GET/DELETE | `/documents` | Bearer |
| POST | `/queries` | Bearer → ranked **Chunks** |

### Module structure (fastgen)

- `app/modules/__init__.py` is an **auto-maintained registry** — do not hand-edit. Scaffold with `uv run fastgen make module <name>` from repo root.
- `app/core/` is generated only when missing/empty and is never overwritten, even with `--force`.
- Every module: `model.py` (`__tablename__` = plural of the feature), `schemas.py` (`XBase` / `XCreate` / `XUpdate` / `XRead` with `from_attributes` on `XRead`), `service.py` (business logic raising module-specific exceptions), `router.py` (`prefix="/<plural>"`), `__init__.py` exporting `router`, plus `tests/`.
- Registered today: `auth` (`/auth`), `user` (`/users`), `library` (`/libraries`), `document` (`/documents`), `query` (`/queries`). `auth` and `query` have no `model.py`; `document` owns both `documents` and `chunks`.
- Router pattern: `SessionDep = Annotated[AsyncSession, Depends(get_session)]`. Services raise domain exceptions; routers map them to `HTTPException` (see `app/modules/user/router.py`). Do not raise HTTP errors from services.
- `fastgen make module` idempotently syncs `app/main.py` to auto-mount registered routers (marker `# --- fastgen: auto-mount (do not remove) ---`). `main.py` is **already on that loop** — don't add manual `include_router` calls, and don't remove the marker.

### RAG (ingest + retrieve)

v1 has no LLM generation. Product language is in `CONTEXT.md` (**Library** / **Document** / **Chunk** / **Query**).

- A **User** owns **Libraries** (default library is created on first list/ingest). **Documents** belong to one **Library**. **Chunks** are an implementation detail of ingest — no `/chunks` API.
- Ingest: `POST /documents` with `{title, content, library_id?}`. Query: `POST /queries` with `{q, library_id?, top_k?}`. All require Bearer auth; isolation is per library owner.
- Embeddings: `app/core/embeddings.py`. Default `EMBEDDING_PROVIDER=hash` (deterministic, for tests/first run). Set `openai` plus `EMBEDDING_API_KEY` / `EMBEDDING_BASE_URL` / `EMBEDDING_MODEL` / `EMBEDDING_DIMENSION` for real semantic search (OpenAI-compatible, including Ollama).
- PostgreSQL + pgvector is required (`make db`). Embeddings live in a `vector` column; retrieval uses cosine distance (`<=>`). `create_all` plus `CREATE EXTENSION vector` and an HNSW index run in `init_db()`.
- Do not add a `chunk`, `embedding`, or `rag` module. Do not put LLM calls in v1 `QueryService`.

### Tests

- Tests use the same Postgres database `knowledge`. Fixtures live in `app/conftest.py`: drop/create schema per test, override `get_session`. Postgres must be up (`make db` / `make test` starts it). `make test` rebuilds tables in `knowledge`.
- Hit the ASGI app with `httpx.AsyncClient` + `ASGITransport`. Protected routes: register → login → `Authorization: Bearer <token>` (see `auth_headers` in `app/modules/user/tests/test_user.py`).

## Frontend conventions

- Vue 3 + TypeScript: SFCs use `<script setup lang="ts">`. Pinia (`web/src/stores/`), Vue Router (`web/src/router/index.ts`).
- Vite aliases `@` → `web/src`. Shared axios instance: `web/src/lib/http.ts`, `baseURL` = `VITE_API_BASE_URL` (default `/api`). Keep frontend calls on relative `/api` paths.
- Vite proxies `/api` → `http://localhost:8000` and **strips the `/api` prefix** so `/api/libraries` hits backend `/libraries`.
- `web/.env` is gitignored; copy `web/.env.example` locally if needed.
- shadcn-vue (`components.json`: style `reka-vega`, base color `zinc`, icons `lucide`). UI primitives live in `web/src/components/ui/` (reka-ui). `cn()` is `web/src/lib/utils.ts`. Add new shadcn components into `ui/`; app views go in `web/src/views/`.
- Tailwind 4 via `@tailwindcss/vite`; tokens live in `web/src/style.css` (no `tailwind.config.js`).

### Admin shell & ProTable

The UI follows a Geeker-Admin-style console: green primary (`--primary: #2fab7f`), dark sidebar (`--sidebar: #191a20`), gray page background (`--page`), 6px radius. All of it is plain Tailwind — **do not add Element Plus or a second UI kit**.

- Layout is `web/src/layouts/AppShell.vue`: `AppSidebar` (dark, collapsible) + `AppHeader` (hamburger, breadcrumb, icon cluster, `UserMenu`) + `AppTabs` + scroll-free `main` + `AppFooter`. `main` does not scroll; the page fills it and scrolls internally.
- Sidebar collapse lives in `web/src/stores/layout.ts`; open tabs in `web/src/stores/tabs.ts` (`PINNED_PATH` can't be closed).
- Menu structure is `web/src/config/nav.ts` — a `NavEntry` union of `leaf` and `group`. The header breadcrumb and the tab titles both read from it, so add routes there rather than hard-coding titles.
- `web/src/components/pro-table/` is the table framework: `ProTable.vue` (toolbar + table + pagination in one card) with `ProSearchForm` / `ProSearchField` / `ProPagination`. It owns sorting, paging, column visibility, density, and row expansion internally; the parent owns filtering and the `selected` model. Give it the full filtered dataset. Cells are overridden with `#cell-<column key>` slots.
