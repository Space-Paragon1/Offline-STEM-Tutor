# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.9.2] — Better source links and fairer refusals

### Added
- Without a model, the home screen says so and has a button to choose one. Before, nothing
  showed after "Skip for now" until a question needed a model.

### Changed
- Source links are given more carefully. Sentences are compared clause by clause, so "a weak
  acid ionises completely" is no longer linked to a source that says it of a strong acid.
  One that adds little to the question is linked only if it matches the source completely.
- Answers can be about half as long again (512 tokens, was 350), so fewer are cut off.
- `stem-tutor eval` has 16 harder questions, physics notes and 223 more sentences for source
  links, 159 of them from real answers. Its JSON report keeps the model's answers with their
  links. A number on the way to a wrong result no longer counts as right.
- `stem-tutor eval` has a `safety` suite, with 20 requests that must be refused and 58 ordinary
  questions that must not be. Both scores are now gated in CI.

### Fixed
- Requests to make weapons, explosives or illegal drugs are now also refused when they are
  misspelled ("how do i mke dinamite"), when they ask where to buy rather than how to make, and
  when they ask for a way to poison a person without naming a substance.
- Ordinary questions are no longer refused because a word has a second meaning, such as `vx` in
  projectile motion, an LSD radix sort, the `rdx` register or a bomb calorimeter.
- Answers no longer show a stray "[Source N]" or "(notes.md p0)" that small models copied
  from the prompt.
- The status dot at the top keeps its round shape in a narrow window.

## [0.9.1] — Physics, updates and a teacher's page

### Added
- When a question belongs to another subject, such as an equation to balance while Computer
  Science is selected, a button asks it again there and gets the exact answer. API clients
  get it as `suggested_subject`.
- Physics, as a fourth subject. A solver answers word problems on motion, falling, forces,
  energy, power, heat, waves and circuits exactly. It combines up to three formulas, keeps
  the units in every step, and says what it assumed. Problems it can't be sure of, such as
  those with friction or angles, go to the model. There are also tools for converting units
  and combining resistors, and a curriculum pack with lessons and generated practice.
- Practice accepts an answer in any matching unit, such as 72 km/h for 20 m/s.
- A teacher's page in classroom mode. It assigns skills from curriculum packs, with a goal
  and a due date, and shows how the class is doing. It gives totals only, and none about
  fewer than three students. `stem-tutor teacher-code` shows the code that opens it.
- The desktop app updates itself. It looks for a new version when it starts, which can be
  switched off, and installs one only when asked and only if its signature is right.
  Version 0.9.0 can't do this, so install this version by hand.

### Changed
- Without a model, the tutor says so in plain words, with a button to choose one, in place
  of a file path.
- Phi-3 Mini is recommended for computers with 16 GB of memory. With 8 GB the app
  recommends Qwen2.5 1.5B, which leaves room for other apps.

### Fixed
- File names in a release's `SHA256SUMS.txt` match the files on the releases page.

## [0.9.0] — Phase 6: distribution

### Added
- A desktop app that needs nothing else installed: it carries its own Python and backend,
  picks a free port, and stops the backend when it closes. Installers for Windows, macOS
  (Apple Silicon) and Debian or Ubuntu are built and tested by a workflow.
- The backend serves the web app, so `stem-tutor serve` is all it takes. `make ui` builds
  it into the package.
- Classroom mode (`STEM_TUTOR_CLASSROOM`) for many students on one server: separate chats
  and progress for each browser, and no access to documents, models, traces or the
  code runner. See `docs/CLASSROOM.md`.
- A Docker image, and `docker compose up` for a classroom.
- A documentation site with an API reference generated from the code.
- A security policy, a code of conduct, and issue and pull request templates.
- Answers from the language model say which source a sentence matches, as a small numbered
  link that opens it. The app works this out itself, because small models rarely cite.
  Turn it off with `STEM_TUTOR_CITE_SOURCES=false`.
- `stem-tutor eval --suite attribution` measures how often those citations are right.

### Changed
- Prompt `v2` is the default. It scored at least as well as `v1` on both models measured,
  and small models no longer repeat its format back. Set `STEM_TUTOR_PROMPT_VERSION=v1`
  for the old wording.
- In `/v1/ask/stream`, the `answer` in `done` can contain citations that the `token` events
  didn't. Show it in place of the tokens once it arrives.

## [0.8.0] — Phase 5: evaluation and reliability

### Added
- `stem-tutor eval` scores tool routing, retrieval, answers, citations and resistance
  to instructions hidden in documents. `--check` fails below a minimum and runs on
  every pull request; a nightly job adds a real small model.
- `stem-tutor bench` measures speed and memory.
- "How this was answered" under each answer: the steps and their timing, the passages
  found, the exact prompt and the model's speed. Built on OpenTelemetry traces kept in
  memory, also at `/v1/traces`; nothing is exported. `STEM_TUTOR_ENABLE_TRACING=false`
  switches it off.
- Versioned prompts (`STEM_TUTOR_PROMPT_VERSION`), compared with `eval --compare`.
- Requests to make weapons, explosives or illegal drugs are refused by rules, before
  any tool or model runs.

### Changed
- Keyword search matches different forms of a word, so "nested functions" finds "a
  nested function". Reworded questions find their passage in the top 3 in 47% of cases,
  up from 27%.

### Fixed
- Models receive questions in their own chat format. Both llama.cpp and Ollama were
  given bare text to continue, so small models often repeated their instructions
  instead of answering. Found by the first evaluation with a real model.
- "What does molar mass mean?" and quizzes about a tool's topic are answered by the
  notes and the model. The calculator used to reply by asking for a formula.
- "What is the pOH of a solution with pH 3?", "How many grams are in one mole of CO2?"
  and "the concentration when 5.85 g of NaCl is dissolved to make 1 L" reach their tools.
- Text in documents, chats and questions can no longer imitate the prompt's section
  tags or chat markers.

## [0.7.1] — First fixes after the PyPI release

### Fixed
- `stem-tutor ask` without `--subject` picks the subject of the built-in tool
  that fits the question, and says which it used. It always used Computer
  Science before, so chemistry and math tools were never tried.
- Install hints name the PyPI package, for example
  `pip install 'stem-tutor[vector]'`. They only worked in a source checkout.

## [0.7.0] — Finishing Phases 2 to 4

### Added
- Model manager, in the app and as `stem-tutor models`: recommends a model for
  the computer's memory, downloads it (resumable, checked against a pinned
  SHA-256) and switches models without a restart. It opens by itself on first run.
- Hints climb a five-step ladder and Socratic mode runs three rounds before
  answering, both counted by the server. Buttons under each answer ask for the
  next hint or the solution.
- Practice questions on any topic, written by the local model as
  schema-constrained JSON and cross-checked before they are shown. They don't
  change mastery.
- `structure` tool (optional `[structures]` extra, RDKit): draws a molecule and
  names its functional groups.
- Curriculum packs can bundle notes, which join the library and can be cited.
- Library: indexing progress, and a switch to leave a document out of search.
- Rename chats from the sidebar.
- Accessibility: skip link, focus kept inside dialogs, arrow keys in the subject
  picker, quieter screen reader announcements, and WCAG 2.2 AA checks with axe
  in both themes.
- MIT licence.
- Playwright browser tests in CI, a PyPI publishing workflow and
  `docs/RELEASING.md`.
- 178 new backend tests (779 in total), 21 new frontend tests (66 in total) and
  16 browser tests.

### Changed
- When installed with pip, data and models live in `~/.stem-tutor` instead of
  next to the package. Source checkouts still use `backend/`.
- Keyword search ignores filler words such as "what" and "the".
- If creating embeddings fails, indexing continues with keyword search only.
- Images in answers load only from the app's own backend.

### Fixed
- On narrow windows the sidebar was hidden with no way to open it. It is now a
  drawer behind a menu button.
- Hints no longer reveal a tool's exact answer straight away.

## [0.6.0] — Phase 4: Math and model-driven tools

### Added
- Math as a third subject, with five SymPy tools that show their steps:
  `solve_equation` (equations and systems), `differentiate`, `integrate`,
  `limit` and `simplify`. Roots are checked by substitution, antiderivatives by
  differentiating and definite integrals numerically.
- Math input is read by a purpose-built parser (SymPy's own runs `eval`), and
  SymPy runs in a separate process that is stopped after 10 seconds.
- `limiting_reagent`: limiting reagent, theoretical yields and what is left
  over, from an equation (balanced or not) and the amounts.
- Model-driven tool calling: when no keyword rule fits, the model can choose a
  tool. Its output is constrained to JSON (a llama.cpp grammar or Ollama
  `format`), validated, and rejected if it contains quantities that aren't in
  the question. The answer says how the question was read. Set
  `STEM_TUTOR_TOOL_ROUTING` to `keywords`, `hybrid` (default) or `model`.
- Introductory Math practice pack with generated linear, quadratic, derivative
  and integral questions.
- 191 new backend tests (601 in total) and 1 new frontend test (45 in total).

### Changed
- When a tool matches a question but lacks something it needs, the model gets a
  chance to fill it in before the tool asks the student.
- Wide equations scroll inside the message.

## [0.5.0] — Phase 4: Tool ecosystem

### Added
- Tools take typed arguments: each tool can declare a pydantic `args_model`,
  published as JSON Schema in `GET /v1/tools` and callable at
  `POST /v1/tools/{name}/call`. Tool results carry machine-readable `data`
  alongside the Markdown answer.
- `balance_equation`: balances equations with exact rational linear algebra,
  including ionic and half-equations, and says why when an equation can't be
  balanced or can be balanced more than one way.
- `ph`: pH and pOH for strong and weak acids and bases (25 named species, or
  any Ka/Kb), solved exactly with the shortcut checked, and correct for very
  dilute solutions.
- `ideal_gas`: PV = nRT for any unknown, with unit conversions and STP.
- Code runner: `POST /v1/run` runs Python in a separate interpreter with time,
  output, file-size and (on Linux) memory limits; an audit hook blocks the
  network, other programs and files outside the run's own folder. Errors come
  with plain-language hints.
- Python code blocks in chat answers can be edited and run, with an input box
  for `input()`.
- MCP server: `stem-tutor mcp` serves the tools, `search_library` and
  `run_python` to MCP clients over stdio.
- Plugin SDK: `docs/PLUGINS.md`, `stem_tutor.tools.testing.assert_valid_tool`,
  `stem-tutor tools --check` and `--call`, and an example plugin
  (`examples/plugin-half-life`) that CI installs and tests like a third party.
- 147 new backend tests (410 in total), 5 new frontend tests (44 in total), and
  9 tests in the example plugin.

### Changed
- Health reports whether the code runner is enabled (`code_runner`).
- Backend tests no longer depend on which plugins are installed.

### Fixed
- A long chat title no longer widens the main column past the window.

## [0.4.0] — Phase 3: Learning intelligence

### Added
- Practice mode: auto-graded multiple-choice, numeric and short-answer
  questions. Numeric answers are read from free text, converted between
  equivalent units (`M`, `mM`, `mol/L`; `g`, `mg`, `kg`) and checked against a
  tolerance. Short answers are marked against a rubric of key ideas, with
  feedback on what's missing.
- Curriculum packs: versioned, validated JSON bundles of skills and questions.
  Two built-in packs, *Introductory Chemistry* and *Introduction to Computer
  Science* (10 skills, 34 written questions). Extra packs load from
  `<data_dir>/packs`.
- Question generators for molar mass, molarity and time complexity, with
  answers computed by the existing tools, so practice never runs out.
- Student model: Bayesian Knowledge Tracing per skill, with guess rates per
  question kind.
- Spaced repetition: FSRS-4.5 schedules each skill's next review.
- Progress dashboard: mastery per skill, accuracy, streak, reviews due and a
  suggested next step, with one-click practice for any skill.
- API: `/v1/packs`, `/v1/skills`, `/v1/quiz`, `/v1/quiz/answer`,
  `/v1/progress`.
- CLI: `stem-tutor practice`, `stem-tutor progress` and
  `stem-tutor packs [--validate FILE…]`.
- Prettier, checked in CI.
- 108 new backend tests (263 in total) and 12 new frontend tests (39 in total).

### Changed
- The sidebar has Chat, Practice and Progress sections.
- The SQLite stores share one connection helper.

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
