PYTHON ?= python
PNPM   := pnpm
UV     := uv
UV_INDEX := --default-index https://pypi.org/simple
export UV_DEFAULT_INDEX := https://pypi.org/simple

WEB_DIR  := web
APP_DIR  := src/app

.PHONY: help setup install sync env db api web dev start test build lint typecheck format count clean

help: ## Show available targets
	@$(PYTHON) -c "import re,pathlib;\
lines=pathlib.Path('Makefile').read_text(encoding='utf-8').splitlines();\
[print(f'{m.group(1):<14} {m.group(2)}') for line in lines if (m:=re.match(r'^([a-zA-Z_-]+):.*?## (.*)$$', line))]"

setup: env db install sync ## Install deps and start PostgreSQL

env: ## Copy .env.example files if missing
	$(PYTHON) scripts/dev.py --env-only

install: ## Install frontend dependencies
	$(PNPM) --dir $(WEB_DIR) install

sync: ## Sync backend dependencies (official PyPI, not tuna)
	$(UV) sync $(UV_INDEX)

db: ## Start PostgreSQL (Docker if available, otherwise local :5432)
	$(PYTHON) scripts/ensure_db.py

api: ## Run the backend (FastAPI) on :8000
	$(UV) run $(UV_INDEX) uvicorn app.main:app --app-dir src --reload --port 8000

web: ## Run the frontend (Vite) on :5173
	$(PNPM) --dir $(WEB_DIR) dev

dev: env ## Run frontend + backend together
	$(UV) run $(UV_INDEX) python scripts/dev.py

start: setup dev ## One-shot: Postgres + install + start both servers

test: db ## Run backend tests against Postgres
	$(UV) run $(UV_INDEX) pytest

build: ## Build the frontend for production
	$(PNPM) --dir $(WEB_DIR) build

lint: ## Lint backend (ruff)
	$(UV) run $(UV_INDEX) ruff check $(APP_DIR)

typecheck: ## Type-check frontend (vue-tsc)
	$(PNPM) --dir $(WEB_DIR) exec vue-tsc -b

format: ## Format backend code (ruff)
	$(UV) run $(UV_INDEX) ruff format $(APP_DIR)

count: ## Count frontend + backend lines of code (per subpackage)
	$(PYTHON) scripts/count.py

clean: ## Remove build artifacts and virtual envs
	$(PYTHON) -c "import shutil,pathlib;\
[shutil.rmtree(p, ignore_errors=True) for p in [pathlib.Path('web/dist'), pathlib.Path('web/node_modules'), pathlib.Path('.venv')]]"
