# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.3.0] — Phase 2: Real-time tutor experience

### Added
- Token streaming: `POST /v1/ask/stream` sends Server-Sent Events (`start`,
  `token`, `error`, `done`). Citations arrive before the first token.
- Stopping a stream (client disconnect) stops generation and frees the model at
  once; the partial answer is saved with route `stopped`.
- Ollama provider (`STEM_TUTOR_LLM_PROVIDER=ollama`) using only the standard
  library, with clear errors when Ollama isn't running or the model isn't pulled.
- Saved conversations in SQLite: `/v1/conversations` to list, create, read,
  rename, delete and export as Markdown. `/v1/ask` and `/v1/ask/stream` accept
  `conversation_id` to load history and save each exchange.
- Document library: `/v1/documents` to list (with chunk counts), upload and
  delete files, with re-indexing, file-name sanitising, a size limit and a
  path-traversal guard. `/v1/documents/{name}/file` serves the original.
- New UI: conversation sidebar, streaming answers with a Stop button, Library
  dialog with drag-and-drop upload, citations that open the cited PDF page,
  LaTeX math and `\ce{}` chemistry (KaTeX + mhchem), highlighted code, copy
  button, dark and light themes, and keyboard shortcuts (Ctrl/Cmd+K new chat,
  Esc to stop).
- Frontend tooling: ESLint (typescript-eslint, react-hooks), Vitest and
  Testing Library with 27 tests, both run in CI.
- 49 new backend tests (155 in total).

### Changed
- `LLMProvider` gained `stream()` and `model_name`; `generate()` is built on
  `stream()`.
- `/v1/health` reports `llm.model` (instead of `llm.model_path`) and
  `index.documents`.
- API routes split into modules under `stem_tutor/api/routes/`.
- Large frontend libraries are split into separate cached chunks.

## [0.2.0] — Phase 1: Foundations

### Added
- Installable backend package `stem_tutor` with `pyproject.toml` and optional
  extras `[llm]`, `[vector]`, `[dev]`.
- Typed settings from `STEM_TUTOR_*` environment variables.
- Tool plugin system: `Tool` protocol, `ToolRegistry`, and discovery of
  third-party tools through the `stem_tutor.tools` entry point.
- `LLMProvider` abstraction with llama.cpp and a deterministic `fake` provider.
- Hybrid retrieval with Reciprocal Rank Fusion.
- Complete periodic table (118 elements), hydrates (`CuSO4·5H2O`), square
  brackets, and common names ("water", "table salt") in the chemistry engine.
- Molar mass answers include a per-element breakdown; molarity answers show
  each step and accept mmol, mg, kg, cm³ and dm³.
- New `complexity` tool for common algorithms' time and space complexity.
- Versioned API under `/v1`, with `/v1/tools`. Responses include `route` and
  `latency_ms`.
- CLI: `stem-tutor serve | ingest | ask | tools`.
- 106 tests, GitHub Actions CI (ruff, mypy strict, pytest on 3.10 and 3.12,
  frontend type-check and build), pre-commit hooks, Makefile.
- UI shows backend/model status and whether each answer came from an exact
  tool or the model, with latency.
- `docs/ROADMAP.md`, `docs/ARCHITECTURE.md`, `CONTRIBUTING.md`.

### Fixed
- The embedding model was reloaded on every question; it is now loaded once.
- BM25/vector de-duplication never worked because vector results read a
  non-existent `chunk_id` field.
- Concurrent requests could crash llama.cpp; generation is now serialised.
- The formula parser silently skipped characters (`"Can"` was read as calcium).
- Page-number-only chunks (e.g. `"1"`) no longer pollute the index.

### Changed
- **Breaking:** API routes moved from `/ask`, `/ingest`, `/health` to `/v1/...`.
- **Breaking:** run the backend with `stem-tutor serve` instead of
  `uvicorn main:app`. Re-run `stem-tutor ingest` once to rebuild the index.
- Indexes are stored as JSONL and `.npy` instead of pickles.
- The model loads in the background, so the server starts immediately.

### Removed
- Unused modules `tutor/ingest.py`, `tutor/retriever.py` (FAISS) and `tutor/llm.py`.
- `backend/requirements.txt` (replaced by `pyproject.toml`).
- Generated files (`.vite/`, `backend/data/index/`) from version control.

## [0.1.0]

- Initial prototype: FastAPI + llama.cpp backend, BM25 and vector retrieval,
  four teaching modes, molar mass and molarity tools, Tauri + React UI.
