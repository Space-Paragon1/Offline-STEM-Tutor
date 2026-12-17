# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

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
