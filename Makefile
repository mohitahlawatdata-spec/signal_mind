# The same commands run on your machine and in GitHub Actions.
.PHONY: up down setup check check-backend check-web smoke quality format

up: ## Start everything
	docker compose up --build

down: ## Stop everything and keep the database
	docker compose down

setup: ## Install backend and web dependencies from the lock files
	cd backend && uv sync --locked
	cd web && npm ci

check: check-backend check-web ## Every check except the full-stack smoke test

check-backend: ## Needs PostgreSQL: docker compose up -d --wait db
	cd backend && uv sync --locked
	cd backend && uv run ruff check .
	cd backend && uv run ruff format --check .
	cd backend && uv run mypy
	cd backend && uv run pytest

check-web:
	cd web && npm run lint
	cd web && npm run format:check
	cd web && npm run typecheck
	cd web && npm test
	cd web && npm run build

smoke: ## Start the whole stack, prove each part works, then stop it
	./scripts/smoke.sh

ifeq ($(wildcard .env),)
# The database from: docker compose up -d --wait db
quality: export DATABASE_URL ?= postgresql://signalmind:signalmind@localhost:5432/signalmind
else
quality: ENV_FILE := --env-file ../.env
endif
quality: ## Measure quality: a free rehearsal, or with SPEND_UP_TO=25 the real models
	cd backend && uv run $(ENV_FILE) python -m signalmind.quality $(SPEND_UP_TO:%=--spend-up-to %)

format:
	cd backend && uv run ruff check --fix . && uv run ruff format .
	cd web && npm run format
