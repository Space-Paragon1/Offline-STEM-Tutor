.DEFAULT_GOAL := help
PY ?= python3

.PHONY: help install install-full serve serve-fake ingest test lint format typecheck check e2e frontend ui docs

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

install: ## Install backend (dev tools, no model runtime) and frontend deps
	cd backend && $(PY) -m pip install -e ".[dev,structures]"
	npm ci

install-full: ## Install backend with llama.cpp and vector search
	cd backend && $(PY) -m pip install -e ".[all,dev]"
	npm ci

serve: ## Run the backend API on :8123
	cd backend && stem-tutor serve --reload

serve-fake: ## Run the backend with the fake model (no GGUF needed)
	cd backend && STEM_TUTOR_LLM_PROVIDER=fake stem-tutor serve --reload

ingest: ## Index documents in backend/data/docs
	cd backend && stem-tutor ingest

frontend: ## Run the web UI on :1420
	npm run dev

ui: ## Build the web app into the backend, so `stem-tutor serve` serves it too
	npm run build
	rm -rf backend/stem_tutor/ui
	cp -R dist backend/stem_tutor/ui

docs: ## Preview the documentation site on :8000
	$(PY) -m pip install -r docs/requirements.txt
	$(PY) -m mkdocs serve

test: ## Run backend and frontend tests
	cd backend && pytest --cov
	npm test

e2e: ## Run the browser and accessibility tests (uses your installed Chrome)
	npm run test:e2e

lint: ## Lint backend and frontend
	cd backend && ruff check . && ruff format --check .
	npm run lint
	npm run format:check

format: ## Auto-format backend and frontend
	cd backend && ruff check --fix . && ruff format .
	npm run format

typecheck: ## Type-check backend and frontend
	cd backend && mypy
	npm run typecheck

check: lint typecheck test ## Everything CI runs except the browser tests (make e2e)
	npm run build
