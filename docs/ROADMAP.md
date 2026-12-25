# Roadmap

> **North star:** the best open-source, fully offline AI tutor. It runs on a
> student's 8 GB laptop with no internet, grounds every answer in real sources,
> uses exact tools instead of guessing at math and chemistry, and can be
> extended by anyone through plugins.

Projects like OpenClaw did not get big because of one clever model call. They got
big because they are **local-first**, **extensible** (skills/plugins), **swappable**
(bring your own model), **easy to install**, and **well engineered** (tests, CI,
docs, releases). This roadmap applies those same traits to the STEM-tutoring
problem.

Each phase ends in something you can ship, demo and talk about in an interview.

---

## Where the project started (audit, Dec 2026)

What already worked: a FastAPI backend with a local llama.cpp model, BM25 + vector
retrieval, four teaching modes, a deterministic molar-mass/molarity tool, and a
Tauri + React chat UI.

What held it back:

| Area | Finding |
|---|---|
| Architecture | One 375-line `main.py` held the routes, model loading, chemistry routing and retrieval merging. Global mutable state everywhere. |
| Dead code | `tutor/ingest.py`, `tutor/retriever.py` (FAISS) and `tutor/llm.py` were never imported. |
| Bug: speed | The vector retriever reloaded the embedding model **on every question**, adding seconds to each request. |
| Bug: retrieval | Vector hits read a `chunk_id` field that doesn't exist (chunks use `id`), so de-duplication between BM25 and vector results never worked. |
| Bug: concurrency | `llama_cpp.Llama` is not thread-safe, and FastAPI runs sync routes in a thread pool, so two requests at once could crash the process. |
| Bug: chemistry | The formula parser silently skipped characters (`"Can"` parsed as calcium), and the periodic table had only 16 elements. |
| Security | Indexes were stored as pickles, which run code when loaded. |
| Quality | No tests, linting, type checking, CI or versioned API. Generated files (`.vite/`, indexes) committed to git. |

---

## Phase 1 — Foundations ✅

**Goal:** turn the prototype into a codebase that a senior engineer would be happy
to review and extend.

- [x] Restructure the backend into an installable package (`stem_tutor`) with `pyproject.toml`, optional extras (`[llm]`, `[vector]`, `[dev]`) and an app factory
- [x] Typed configuration from environment variables (`STEM_TUTOR_*`) via pydantic-settings
- [x] **Tool plugin system**: a `Tool` protocol, a registry, and third-party discovery through Python entry points (`stem_tutor.tools`)
- [x] **LLM provider abstraction**: `llama_cpp` (thread-safe, lazy-loaded) and a deterministic `fake` provider so the whole app runs and tests without a 2 GB model
- [x] Hybrid retrieval rebuilt with **Reciprocal Rank Fusion**, cached embedding model, correct de-duplication, and pickle-free index storage (`.npy` + JSONL)
- [x] Chemistry engine rewrite: all 118 elements, strict parser with hydrates (`CuSO4·5H2O`), brackets, and clear errors
- [x] Versioned API (`/v1/...`), request validation with enums, structured responses that say *which tool or model* answered and how long it took
- [x] CLI: `stem-tutor serve | ingest | ask`
- [x] Test suite (pytest) covering tools, parsing, chunking, retrieval, prompts and the HTTP API
- [x] CI on GitHub Actions: ruff lint + format check, mypy, pytest with coverage, frontend type-check + build
- [x] `ARCHITECTURE.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, Makefile, pre-commit hooks
- [x] Repo hygiene: stop tracking generated files

**Resume line:** *Re-architected an offline AI tutor (FastAPI, llama.cpp) into a
plugin-based system with hybrid BM25/vector retrieval (RRF), fixed a per-request
model reload that cost seconds per query, and added CI with lint, type checks and
a test suite.*

---

## Phase 2 — Real-time tutor experience ✅

**Goal:** make it feel as responsive as ChatGPT on a CPU-only laptop.

- [x] **Token streaming** over Server-Sent Events (`POST /v1/ask/stream`); the UI renders tokens as they arrive and can cancel generation
- [x] **Ollama provider** alongside llama.cpp, so users can pick any local model
- [x] **Model manager**: list, download (resumable, with SHA-256 checks) and switch GGUF models from the UI or `stem-tutor models`; first-run setup
- [x] **Persistent conversations** in SQLite: sidebar of past chats, rename, delete, export to Markdown
- [x] **Document library UI**: drag-and-drop PDFs, click a citation to open the page, indexing progress, and a switch to leave a document out of search
- [x] UI overhaul: LaTeX math (KaTeX), syntax-highlighted code, chemical equations (mhchem), dark mode, keyboard shortcuts, and automated WCAG 2.2 AA checks in both themes *(a pass with a real screen reader is worth doing before v1.0)*
- [x] Frontend tooling: ESLint, Prettier, Vitest + React Testing Library, and Playwright browser tests, in CI

**Resume line:** *Built token streaming over SSE and a model manager for local
LLMs, cutting time-to-first-token from ~N s to ~M ms on an 8 GB laptop.*
(Measure both numbers; real numbers are what make this line credible.)

---

## Phase 3 — Learning intelligence ✅

**Goal:** go from "chatbot that answers" to "tutor that knows what you know."

- [x] **Structured outputs**: the model writes practice questions on any topic as schema-constrained JSON, which is validated and cross-checked before the student sees it *(still to do: measure how often real small models get them right, in Phase 5)*
- [x] **Auto-graded quizzes**: multiple choice, numeric (with tolerance and units), and short answer graded against a rubric
- [x] **Student model**: Bayesian Knowledge Tracing per skill (e.g. *stoichiometry*, *recursion*), updated from quiz results
- [x] **Spaced repetition** (FSRS-4.5) to schedule review of weak skills
- [x] **Progress dashboard**: mastery per topic, streaks, suggested next lesson
- [x] **Curriculum packs**: versioned bundles of skills and question banks, with question generators and notes that join the library
- [x] Mode improvements: Socratic mode runs a set number of rounds and hints climb a five-step ladder, both counted by the server

**Resume line:** *Implemented Bayesian Knowledge Tracing and FSRS spaced
repetition to personalise practice, using grammar-constrained LLM output for
reliable auto-graded quizzes.*

---

## Phase 4 — Tool ecosystem (the "OpenClaw" layer) ✅

**Goal:** make the tutor extensible by the community, the way OpenClaw is
extensible through skills.

- [x] **Plugin SDK**: documented `Tool` interface with typed arguments ([docs/PLUGINS.md](PLUGINS.md)), a contract checker (`stem-tutor tools --check`), and an example plugin package that doubles as the template *(the PyPI workflow is ready; publishing needs the one-time setup in [RELEASING.md](RELEASING.md))*
- [x] **Sandboxed code runner** for CS: student Python runs in a separate interpreter with time, output, file and (on Linux) memory limits and an audit hook, and errors are explained in plain language
- [x] **Chemistry tools**: equation balancer (exact linear algebra, ionic equations), pH for strong and weak acids and bases, ideal gas law, limiting reagent and theoretical yield, and skeletal structures with functional groups (RDKit, optional)
- [x] **Math tools**: SymPy-backed equations, systems, derivatives, integrals, limits and simplifying, with steps and independent checks, read by a safe parser and run in a time-limited process; Math is a third subject with its own practice pack
- [x] **LLM-driven tool calling**: the model chooses a tool and fills in its arguments under a JSON grammar when keyword rules don't fit; arguments are validated and must be grounded in the question *(still to do: measure accuracy on real small models, in Phase 5)*
- [x] **MCP server**: `stem-tutor mcp` exposes the tools, library search and code runner over the Model Context Protocol, so other agents (Claude, IDEs) can use them

**Resume line:** *Designed a plugin SDK and MCP server so third-party tools
(sandboxed code execution, equation balancing, symbolic math) plug into the tutor
without core changes.*

---

## Phase 5 — Evaluation and reliability (in progress)

**Goal:** prove the tutor is correct with numbers, and stop regressions in CI.

- [x] **Eval harness** (`stem-tutor eval`, [docs/EVALUATION.md](EVALUATION.md)): golden question sets per subject, with tool-routing accuracy, retrieval recall@k and MRR, citation faithfulness (the app matches sentences to sources itself, since small models don't), and answer correctness (exact match for numeric, rubric for prose)
- [ ] **Benchmarks**: latency (p50/p95), tokens per second and peak RAM across model sizes and CPU tiers, published in the docs *(`stem-tutor bench` is built and [measured](BENCHMARKS.md) with the smallest model; still to do: larger models and ordinary laptops)*
- [x] **CI gates**: evals run on every PR with the fake provider for routing and retrieval, plus a nightly job with a real small model
- [x] **Observability**: OpenTelemetry traces kept on the machine (no telemetry leaves the device), with a debug panel in the UI showing retrieved chunks and prompt
- [x] **Prompt versioning** and A/B comparison through the eval harness
- [ ] Safety: refusal tests for dangerous chemistry, prompt-injection tests against uploaded documents *(the refusal rules and the injection tests are in; still to do: a reviewed set of requests that must be refused)*

**Resume line:** *Built an evaluation pipeline measuring retrieval recall@5,
tool-routing accuracy and answer faithfulness, gating every PR in CI.*

---

## Phase 6 — Distribution and v1.0 ✅

**Goal:** a non-technical student can install it in two minutes.

- [x] Bundle the Python backend into the desktop app, which starts and stops it *(a self-contained Python instead of PyInstaller, so the math tools and code runner can start their own processes)*
- [x] Installers for Windows, macOS and Linux, built, installed and tested by a GitHub Actions release workflow *(paid signing certificates are in the final wrap-up phase)*
- [x] **Automatic updates**: the app looks for a new version, asks, checks the signature, installs it and restarts *(needs the one-time signing key in [RELEASING.md](RELEASING.md))*
- [x] **Docker image** and `docker compose` for [classroom mode](CLASSROOM.md): the backend serves the web app, each student has their own chats and progress, and shared settings are locked
- [x] Documentation site (MkDocs Material): quick start, user guide, plugin guide, API reference generated from OpenAPI
- [x] Semantic versioning, release notes, issue and PR templates, code of conduct, security policy

**Resume line:** *Shipped v1.0 as signed cross-platform installers with an
auto-updating Tauri shell and bundled Python backend.*

---

## Phase 7 — Stretch goals (in progress)

- [x] **Teacher dashboard** for [classroom mode](CLASSROOM.md): assign skills from curriculum packs, and see how the class is doing as totals that never show one student
- [x] **Physics**: a solver that carries units through every step, for word problems on motion, forces, energy, heat, waves and circuits; unit conversion; generated practice and lessons
- [ ] Biology
- [ ] Multilingual tutoring with multilingual embeddings and UI translation
- [ ] Voice input and output with local Whisper and Piper
- [ ] Mobile companion app

---

## Final wrap-up phase

**Goal:** show the finished project to the world. Do this last, when everything else we
want is built.

- [x] **Answer quality**: check the source links with a real model, using the nightly evaluation, and improve the matching
- [ ] **Signing certificates**: pay for an [Apple Developer](https://developer.apple.com/programs/) membership and a Windows code signing certificate, so nobody sees a warning when installing *(Alex; then follow [RELEASING.md](RELEASING.md#signing-the-installers))*
- [x] **README showcase**: screenshots and a short demo GIF
- [ ] **Landing page**: turn the documentation home page into one with download links for each system
- [ ] **Launch video**
- [ ] **Launch post**: a write-up, then Show HN and Reddit

---

## How to use this roadmap

- Each checkbox should become a GitHub issue, grouped into one milestone per phase.
- Ship each phase as a tagged release (`v0.2.0`, `v0.3.0`, …) with a changelog entry.
- Record a short demo GIF at the end of every phase; it goes in the README and on your resume.
- Measure before and after. A resume line with a real number beats three without one.
