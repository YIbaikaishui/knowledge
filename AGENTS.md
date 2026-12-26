# AGENTS.md

## Repo layout

Three top-level parts, one "knowledge" app:

- `src/app/` — FastAPI backend (Python 3.11, async SQLAlchemy, **PostgreSQL + pgvector**). Standard **layered / src layout**: `api/`, `application/`, `domain/`, `infrastructure/`, `core/`. Run/import it as the `app` package via `--app-dir src` (uvicorn) / `pythonpath=["src"]` (pytest).
- `web/` — Vue 3 + Vite 8 + Tailwind 4 + shadcn-vue frontend (pnpm).
- `package/` — `fastgen-cli` (v0.6.0), a nest-cli-style FastAPI module scaffolder. Installed as a **local editable dependency** (`[tool.uv.sources]` in root `pyproject.toml`). It is a **git submodule** (`.gitmodules` → `https://github.com/YIbaikaishui/fastgen-cli.git`); on a fresh clone the directory is empty and `uv sync` fails until the submodule is initialized. This repo both consumes and ships it.

The root `README.md` documents setup, the HTTP surface and feature docs. Domain/product language lives in `CONTEXT.md`.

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
| Backend lint | `make lint` / `uv run ruff check src/app` |
| Backend format | `make format` / `uv run ruff format src/app` |
| Frontend typecheck | `make typecheck` / `pnpm --dir web exec vue-tsc -b` |
| App tests | `make test` / `uv run pytest` |
| Package tests | `cd package && uv run pytest` |
| Package lint | `cd package && uv run ruff check src` |
| List modules | `uv run fastgen list` |
| Scaffold a module | `uv run fastgen make module <name>` (from **repo root**) |

`make lint` / `make format` cover `src/app/` only.

## Git & version control

- **Never commit, push, or open PRs on your own initiative.** Only when the user explicitly asks.
- Two git repos: workspace root, and `package/` (the submodule). Target the correct one. `git` inside an **uninitialized** `package/` silently walks up to the root repo.
- Don't modify git config, skip hooks, or force-push unless the user explicitly asks.
- Don't commit `.env`, `*.db`, `.venv`, or secrets. `web/.env` is gitignored; `web/.env.example` is the committed template.

## Backend conventions

- Use `uv` for all Python tooling (`.python-version` = 3.11). Dev tools (ruff, pytest, httpx) live in `[dependency-groups].dev`. Don't add `pip`-installed deps.
- ruff: `line-length = 100`, `B008` ignored (FastAPI's idiomatic `Depends()` in defaults).
- **No Alembic in this app.** Tables are created at startup via `prepare_schema` / `Base.metadata.create_all` against PostgreSQL (`postgresql+asyncpg://knowledge:knowledge@localhost:5432/knowledge`). Enable pgvector with `CREATE EXTENSION vector` and an HNSW index in `init_db()`. Columns added after first deploy (`documents.source_path`, `documents.content_hash`) are back-filled by idempotent `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` + `CREATE INDEX IF NOT EXISTS` in `prepare_schema`, so old databases keep working without losing data. The `memories` table (M3) is new, so `create_all` creates it (plus its btree indexes); its HNSW index `ix_memories_embedding_hnsw` is created idempotently in `prepare_schema`. Schema resets: drop the Docker volume (`docker compose down -v`) or the `knowledge` database; don't expect other `ALTER TABLE`s. `uv run fastgen init alembic` can add migrations, but do not introduce them unless asked.
- `sqlmodel` is in root dependencies; **models use SQLAlchemy `Mapped[...]` on `app.infrastructure.database.Base`**, not SQLModel. Match that.
- Settings: pydantic-settings in `src/app/core/config.py` (`.env` / env vars). Copy root `.env.example` locally. Default `DATABASE_URL` is Postgres; there is **no SQLite** (aiosqlite is not a dependency).
- Passwords: `pwdlib` argon2 via `src/app/core/security.py`. JWTs: PyJWT HS256, `sub` is the user id as a string.
- Auth dependency: `CurrentUser` in `src/app/api/deps.py` (`OAuth2PasswordBearer`, `tokenUrl="/auth/login"`). Login itself is a **JSON** body (`email` + `password`), not OAuth2 form data — Swagger's password-flow "Authorize" will not match the real login endpoint.
- No CORS middleware. FastAPI has **no `/api` prefix**; routes are `/health`, `/auth`, `/users`, `/libraries`, `/documents`, `/queries`, `/api-keys`, `/memories`.

### HTTP surface

| Method | Path | Auth |
| --- | --- | --- |
| GET | `/health` | public |
| POST | `/auth/register` | public |
| POST | `/auth/login` | public → `{ access_token, token_type }` |
| GET | `/auth/me` | Bearer |
| GET | `/users` | Bearer → only the caller's own account |
| POST | `/users` | Bearer → always 403; accounts are created via `/auth/register` |
| GET/PATCH/DELETE | `/users/{id}` | Bearer, self only (other users → 403, missing → 404) |
| GET/POST/PATCH/DELETE | `/libraries` | Bearer |
| POST | `/documents` | Bearer (JSON `{title, content, library_id?}`) |
| POST | `/documents/upload` | Bearer (multipart `file` + optional `title`, `library_id`; UTF-8 text ≤ 2 MB) |
| GET | `/documents` | Bearer — `library_id?`, `limit?` (default 100, max 500), `offset?` |
| POST | `/documents/reindex` | Bearer — batch re-embed `library_id?` (owned library or all of the caller's libraries) → `{reindexed_documents, reindexed_chunks}` |
| POST | `/documents/sync` | Bearer or API key — incremental repo sync `{library_id?, files: [{source_path, title?, content}], prune?, dry_run?, manifest?}`; matches `(library_id, source_path)` by `content_hash` → `added` / `updated` / `skipped` / `pruned` + `results[]`; unchanged files never call embedding; prune keeps `files` paths ∪ `manifest`; 409 on dimension mismatch, 413 on limits, 422 on unsafe/duplicate paths, 400 on empty/NUL content |
| GET | `/documents/{id}/chunks` | Bearer — chunk previews `[{chunk_index, char_count, content}]`, no embeddings |
| GET/PATCH/DELETE | `/documents/{id}` | Bearer; PATCH edits `title`/`content`, content changes re-chunk + re-embed |
| POST | `/documents/{id}/reindex` | Bearer |
| POST | `/queries` | Bearer or API key → ranked **Chunks**; `{q, library_id?, top_k?, mode?}` with `mode` = `hybrid` (default) / `vector` / `keyword`; hits carry `matched_by`, ranks, `rrf_score` |
| POST | `/queries/ask` | Bearer or API key → retrieved hits + optional LLM answer & citations; same `mode`; response `retrieval_mode` echoes it; degrades to `retrieval_only` without `LLM_API_KEY`, 502 on LLM failure |
| POST | `/api-keys` | **JWT only** → 201, returns plaintext `kb_...` key exactly once (only SHA-256 digest + 8-char prefix are stored) |
| GET | `/api-keys` | **JWT only** → masked keys (`key_prefix`, `last_used_at`, `created_at`; no `key`/`key_hash`) |
| DELETE | `/api-keys/{id}` | **JWT only** → soft revoke (204, idempotent; foreign/missing → 404); revoked keys fail with 401 on the next request |
| POST | `/memories` | Bearer or API key → 201, write a layered memory `{content, scope?, layer?, title?, tags?, source_ref?}` (defaults `scope="global"`, `layer="fact"`, title from content's first line); embeds `content`; 409 on dimension mismatch, 502 on embedding failure |
| GET | `/memories` | Bearer or API key — `scope?`, `layer?` (`raw`/`fact`/`preference`/`decision`), `limit?` (default 100, max 500), `offset?`; newest updated first; responses never include `embedding` |
| POST | `/memories/search` | Bearer or API key — `{q, scope?, layer?, mode?, top_k?}` with `mode` = `hybrid` (default) / `vector` / `keyword`; reuses M1 keyword scoring + RRF(k=60) via `fuse_rankings`; hits carry `matched_by`, ranks, `rrf_score`; `keyword` never calls embedding; search embed failure → 502 |
| GET/PATCH/DELETE | `/memories/{id}` | Bearer or API key, owner only (foreign/missing → 404); PATCH re-embeds only when `content` changes (409/502 keep old data); `source_ref: null` clears the reference; DELETE → 204 |

### Module structure (vertical slices)

The backend uses a **vertical-slice / layered hybrid** under `src/app/`: shared infrastructure and config live at the top level, while each business domain is its own **module** (`modules/<domain>/`) that is itself layered. Cross-module imports are allowed within the app.

- Top-level shared:
  - `core/` — cross-cutting, framework-agnostic config (`config.py`) and security (`security.py`). `app.core.config.settings` is the only settings object.
  - `infrastructure/` — low-level cross-domain adapters: `database.py` (`Base`, `engine`, `async_session`, `get_session`, `SessionDep`, `prepare_schema`, `init_db`), `vector.py` (pgvector `EmbeddingVector`), `embeddings.py` (hash/openai providers), `chunking.py` (`split_text`).
- `modules/` — one folder per business domain (`auth`, `user`, `library`, `document`, `query`, `api_key`, `memory`). Each module internally follows layered / ports-adapters:
  - `domain/` — entity `model.py` + repository `repository.py` `Protocol`. **No I/O or framework imports** (except SQLAlchemy `Base` for models). `__tablename__` = plural of the feature; `document/domain/model.py` also owns `Chunk`.
  - `application/` — use cases + DTOs: `schemas.py` (`XBase`/`XCreate`/`XUpdate`/`XRead` with `from_attributes` on `XRead`) and `*_service.py`. Services raise domain exceptions (`UserError` subclasses, etc.); **do not raise HTTP errors here**. Services take repository ports via constructor (e.g. `DocumentService.from_repositories(...)`).
  - `infrastructure/` — `Sql*Repository` implementations of that module's port(s).
  - `api/` — FastAPI only: `router.py` (`prefix="/<plural>"`) maps domain exceptions to `HTTPException` and wires `SessionDep`/repo → service. `user/api/deps.py` defines shared `CurrentUser` (JWT via `get_session`); other modules import it from there.
- `main.py` — builds the `app`; routers are mounted **explicitly** via `include_router` (no auto-registry).

Cross-module wiring today: `auth` → `user` (service/schemas/`CurrentUser`); `document` and `query` → `library` (service/repo); `user/api/deps.py` → `api_key` (resolves `X-API-Key` / `Bearer kb_...` to the key's owner); `memory` → `query` (shared keyword SQL scoring + RRF `fuse_rankings`) and `user` (`CurrentUser`). `CurrentUser` accepts a JWT or an API key; `CurrentJwtUser` (JWT only) guards `/api-keys/*`.

- `src/app/mcp_server.py` — standalone stdio MCP server (stdlib JSON-RPC 2.0 + `httpx`) that proxies the HTTP API using `KNOWLEDGE_API_URL` + `KNOWLEDGE_API_KEY`; exposes 7 tools: `list_libraries`, `search_knowledge`, `ask_knowledge`, `get_document_chunks`, `save_memory`, `search_memory`, `list_memories`. It imports nothing from `app.*`, so `uv run python src/app/mcp_server.py` works directly. Tests: `src/app/tests/test_mcp_server.py` (offline, `httpx.MockTransport` + subprocess pipe).
- `src/app/sync_cli.py` — standalone incremental sync CLI (stdlib only, no `app.*` imports, `urllib.request` transport), runnable as `uv run python src/app/sync_cli.py <DIR>`; scans a directory, uploads POSIX relative paths in batches (≤200 files, ≤8 MiB) to `POST /documents/sync`, sends `--prune` as a final `files: []` request carrying the full `manifest` of scanned paths so earlier batches are never pruned. Tests: `src/app/tests/test_sync_cli.py` (offline fake transport). Contract: `docs/specs/M2-doc-sync-cli.md`.
- `src/app/eval_cli.py` — standalone retrieval evaluation CLI (M4), no new dependencies, runnable as `uv run python src/app/eval_cli.py`. Pure functions for `Recall@K` / `HitRate@K` / `MRR@K` / `NDCG@K` (document-level: hits are deduplicated by `document_id`), dataset validation, and Markdown/JSON rendering; `--mode direct` (default) builds a throwaway `m4_eval_<hex>` PostgreSQL **schema** with schema-qualified DDL (never `prepare_schema`, which would ALTER `public`), ingests via the real `DocumentService` and queries via the real `QueryService`, then drops the schema in `finally`; `--mode http` uses `KNOWLEDGE_API_URL` + `KNOWLEDGE_API_KEY` against a running API through a temporary library. Reports must state that `EMBEDDING_PROVIDER=hash` is a pseudo-random baseline. Dataset: `eval/dataset.json` (17 docs ≤ 500 chars, 30 queries in 4 categories). Tests: `src/app/tests/test_eval_cli.py` (offline). Contract: `docs/specs/M4-eval-benchmark.md`; measured baseline: `docs/benchmarks/retrieval-baseline.md`.
- `docs/specs/` — SDD docs: `ROADMAP.md` (M1–M4 roadmap), `M1-hybrid-apikey-mcp.md` (hybrid/API key/MCP), `M2-doc-sync-cli.md` (incremental sync API + CLI, prune/dry-run semantics, limits, acceptance criteria), `M3-chat-memory.md` (layered memory model, `/memories` contract, MCP memory tools, Chat_Memory page, acceptance criteria), `M4-eval-benchmark.md` (metric definitions, dataset schema, direct/http runners, honesty rules, acceptance criteria). `docs/INTERVIEW.md` is the architecture overview (module responsibilities, trade-offs, measured numbers, known limitations).

This project was previously a flat `fastgen-cli` `app/modules/` layout with an auto-maintained registry. That registry is **gone** — do not reintroduce module-style auto-mounting or hand-edit any registry. `fastgen` tooling is still a local editable dependency but is no longer the canonical way to add backend features; follow the vertical-slice structure above instead.

### RAG (ingest + retrieve + optional answer)

Retrieval needs no LLM. Product language is in `CONTEXT.md` (**Library** / **Document** / **Chunk** / **Query**).

- A **User** owns **Libraries** (default library is created on first list/ingest). **Documents** belong to one **Library**. **Chunks** are an implementation detail of ingest — no `/chunks` API.
- Ingest: `POST /documents` with `{title, content, library_id?}`. Query: `POST /queries` with `{q, library_id?, top_k?}`. All require Bearer auth; isolation is per library owner.
- File ingest: `POST /documents/upload` (`multipart/form-data`, needs `python-multipart`) accepts UTF-8 `.txt/.md/.markdown/.json/.csv` up to 2 MB; title defaults to the filename stem. `PATCH /documents/{id}` edits `title`/`content`; a content change re-chunks and re-embeds in one transaction (dimension mismatch → 409, old chunks kept).
- Embedding writes go through `app/infrastructure/vector.py` `EmbeddingVector`; its `bind_expression` casts bound params to `vector` so SQLAlchemy's multi-row `insertmanyvalues` keeps working with the asyncpg pgvector codec.
- Embeddings: `app/infrastructure/embeddings.py`. Default `EMBEDDING_PROVIDER=hash` (deterministic, for tests/first run). Set `openai` plus `EMBEDDING_API_KEY` / `EMBEDDING_BASE_URL` / `EMBEDDING_MODEL` / `EMBEDDING_DIMENSION` for real semantic search (OpenAI-compatible, including Ollama).
- PostgreSQL + pgvector is required (`make db`). Embeddings live in a `vector` column; retrieval uses cosine distance (`<=>`). `create_all` plus `CREATE EXTENSION vector` and an HNSW index run in `init_db()`.
- Do not add a `chunk`, `embedding`, or `rag` domain feature (they are infrastructure/application concerns only). `POST /queries/ask` (LLM grounded answering) lives in `modules/query` and is a mode of **Query**: `app/infrastructure/llm.py` talks to an OpenAI-compatible `/chat/completions` endpoint (`LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL`, optional, never validated at startup). No key → `mode="retrieval_only"` with `answer=null`; LLM failure → 502. `POST /queries` stays retrieval-only.
- `GET /documents` is paginated (`limit` default 100, `offset` 0) but still returns a plain list; `POST /documents/reindex` computes every new vector before a single commit so dimension/provider failures never corrupt stored embeddings.
- Hybrid retrieval: `app/modules/query/domain/keyword.py` (tokenizer + scoring constants), `app/modules/query/infrastructure/keyword_sql.py` (shared parameterised SQLAlchemy keyword scoring expression over any text haystack; no `pg_trgm` dependency, no user input interpolated into SQL), `app/modules/query/infrastructure/chunk_repository.py` (`search` = pgvector cosine, `keyword_search` = keyword score over chunk content), `app/modules/query/application/fusion.py` (RRF `k=60`, pure functions: generic `fuse_rankings` + chunk-shaped `fuse_hybrid_hits`). Default `mode` is `hybrid`; `keyword` never calls the embedding provider.
- Chat Memory (M3): `app/modules/memory/` vertical slice; `MemoryItem` (`memories` table) holds `user_id`, `scope`, `layer` (`raw` = L0, `fact` = L1 default, `preference`/`decision` = L2), `title`, `content`, `tags` (comma-separated `varchar(500)`, exposed as `list[str]`), `embedding` (`EmbeddingVector`), `source_ref` (relative POSIX only), timestamps. `MemoryService` embeds `content` only (write: dimension mismatch → 409, failure → 502; search failure/mismatch → 502); `SqlMemoryRepository.keyword_search` scores `title || content || tags` with the shared keyword SQL helper, `vector_search` uses pgvector cosine with `user_id`/`scope`/`layer` filters, and hybrid search fuses both with `fuse_rankings`. Every read/write is scoped to `user_id` (foreign or missing → 404). No LLM extraction, dedupe, decay or expiry in this round. DB tests: `src/app/tests/test_memory.py`; contract: `docs/specs/M3-chat-memory.md`.
- Incremental sync (`app/modules/document/application/document_service.py` `sync` + `normalize_source_path` + `content_hash_for`): documents gain nullable `source_path` (POSIX relative, ≤500 chars) and `content_hash` (SHA-256 hex of stripped content). Identity is `(library_id, source_path)`; only documents with a `source_path` are sync-managed, so `prune=true` never deletes manual documents. Title-only changes update metadata without embedding; unchanged hashes skip embedding entirely. The whole batch is validated and embedded before a single `apply_sync` transaction; `dry_run` returns the same plan with no writes/embeddings. Limits: ≤2 MiB per file, ≤200 files and ≤8 MiB total per request. `DocumentRead` exposes both fields (nullable, backward compatible); `PATCH /documents/{id}` refreshes `content_hash` on content edits. DB tests: `src/app/tests/test_document_sync.py`.

### Tests

- Tests use the same Postgres database `knowledge`. Fixtures live in `src/app/conftest.py`: drop/create schema per test, override `get_session`. Postgres must be up (`make db` / `make test` starts it). `make test` rebuilds tables in `knowledge`.
- Hit the ASGI app with `httpx.AsyncClient` + `ASGITransport`. Protected routes: register → login → `Authorization: Bearer <token>` (see `auth_headers` in `src/app/tests/test_user.py`).

## Frontend conventions

- Vue 3 + TypeScript: SFCs use `<script setup lang="ts">`. Pinia (`web/src/stores/`), Vue Router (`web/src/router/index.ts`).
- Vite aliases `@` → `web/src`. Shared axios instance: `web/src/lib/http.ts`, `baseURL` = `VITE_API_BASE_URL` (default `/api`). Keep frontend calls on relative `/api` paths.
- Auth token: stored in `localStorage` under `knowledge_access_token` (`web/src/lib/auth-token.ts`). `http.ts` injects it as a `Bearer` header and, on any non-login 401, clears it and redirects to `/login`.
- Vite proxies `/api` → `http://localhost:8000` and **strips the `/api` prefix** so `/api/libraries` hits backend `/libraries`.
- `web/.env` is gitignored; copy `web/.env.example` locally if needed.
- shadcn-vue (`components.json`: style `reka-vega`, base color `zinc`, icons `lucide`). UI primitives live in `web/src/components/ui/` (reka-ui). `cn()` is `web/src/lib/utils.ts`. Add new shadcn components into `ui/`; app views go in `web/src/views/`.
- Per-resource API wrappers in `web/src/api/*.ts` (thin typed calls over the shared `http` instance) + shared response types in `web/src/types/` + feature composables in `web/src/composables/` (`useWiki.ts` owns the wiki page's state, `useMemories.ts` owns the Chat_Memory page state). Feature UI (dialogs) lives in `web/src/components/wiki/` and `web/src/components/chat-memory/`; pages live in `web/src/views/wiki/`, `web/src/views/chat-memory/`, `web/src/views/api-keys/`. Shared retrieval display helpers (`matchSourceBadge`, `scoreLabel`, `scoreTitle` → 「向量+关键词」 badge and RRF/cosine/keyword score labels) live in `web/src/lib/retrieval.ts` and are used by both the Wiki hit list and the memory search dialog; layer labels/colors live in `web/src/lib/memory.ts`.
- Tailwind 4 via `@tailwindcss/vite`; tokens live in `web/src/style.css` (no `tailwind.config.js`).

### Admin shell & ProTable

The UI follows a Geeker-Admin-style console: green primary (`--primary: #2fab7f`), dark sidebar (`--sidebar: #191a20`), gray page background (`--page`), 6px radius. All of it is plain Tailwind — **do not add Element Plus or a second UI kit**.

- Layout is `web/src/layouts/AppShell.vue`: `AppSidebar` (dark, collapsible) + `AppHeader` (hamburger, breadcrumb, icon cluster, `UserMenu`) + `AppTabs` + scroll-free `main` + `AppFooter`. `main` does not scroll; the page fills it and scrolls internally.
- Sidebar collapse lives in `web/src/stores/layout.ts`; open tabs in `web/src/stores/tabs.ts` (`PINNED_PATH` can't be closed).
- Menu structure is `web/src/config/nav.ts` — a `NavEntry` union of `leaf` and `group`. The header breadcrumb and the tab titles both read from it, so add routes there rather than hard-coding titles.
- `web/src/components/pro-table/` is the table framework: `ProTable.vue` (toolbar + table + pagination in one card) with `ProSearchForm` / `ProSearchField` / `ProPagination`. It owns sorting, paging, column visibility, density, and row expansion internally; the parent owns filtering and the `selected` model. Give it the full filtered dataset. Cells are overridden with `#cell-<column key>` slots.
