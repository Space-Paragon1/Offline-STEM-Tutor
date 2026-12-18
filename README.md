# Offline STEM Tutor

[![CI](https://github.com/Space-Paragon1/Offline-STEM-Tutor/actions/workflows/ci.yml/badge.svg)](https://github.com/Space-Paragon1/Offline-STEM-Tutor/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Typed](https://img.shields.io/badge/mypy-strict-blue)

An AI tutor for **Computer Science** and **Chemistry** that runs entirely on a
student's laptop. No cloud APIs, no internet, no data leaving the device.

- **Local LLM** through llama.cpp (any GGUF model) or Ollama; tested with Phi-3 Mini 3.8B on an 8 GB CPU-only laptop
- **Streams answers token by token** over Server-Sent Events, with a Stop button that frees the model immediately
- **Saved conversations** in SQLite: search back through past chats, export any of them to Markdown
- **Your own library**: drag PDFs into the app, and click a citation to open the exact page
- **Renders the notation STEM needs**: LaTeX math, `\ce{}` chemical equations and highlighted code
- **Hybrid retrieval** over your own PDFs and notes: BM25 + embeddings, fused with Reciprocal Rank Fusion, with citations
- **Exact tools before the model**: molar mass, molarity and algorithm complexity are computed, not guessed, and show their working
- **Plugin system**: add tools as Python packages through entry points
- **Four teaching modes**: Explain, Socratic, Hints, Quiz
- **Auto-graded practice** from versioned curriculum packs: multiple choice, numeric answers with units and tolerance, and short answers marked against a rubric. Chemistry and complexity questions are generated, so practice never runs out
- **Knows what you know**: Bayesian Knowledge Tracing estimates mastery per skill, and FSRS spaced repetition schedules each skill's next review
- **Progress dashboard** with mastery per skill, streaks, reviews due and a suggested next step

> **Status:** Phases 1–3 of the [roadmap](docs/ROADMAP.md) are done, apart
> from the model manager and LLM-written quizzes. Next up: the tool ecosystem
> (Phase 4).

## How it works

```mermaid
flowchart LR
    Q[Question] --> T{Tool matches?}
    T -- yes --> A1[Exact answer<br/>with working]
    T -- no --> R[Hybrid retrieval<br/>BM25 + vectors → RRF]
    R --> P[Prompt: subject + mode<br/>+ sources + history]
    P --> L[Local LLM]
    L --> A2[Answer + citations]
```

Every answer is labelled with where it came from (`tool:molar_mass`, `llm`) and
how long it took. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for details.

## Quick start

Requires Python 3.10+ and Node.js 22+.

```bash
git clone https://github.com/Space-Paragon1/Offline-STEM-Tutor.git
cd Offline-STEM-Tutor
python3 -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
```

**Try it without a model** (tools work; the LLM is replaced by a stub):

```bash
make install
make serve-fake      # backend on http://127.0.0.1:8123
make frontend        # in a second terminal: UI on http://localhost:1420
```

**Full setup with a real model:**

```bash
make install-full    # adds llama-cpp-python and sentence-transformers
# Put a GGUF model at backend/models/model.gguf (e.g. Phi-3 Mini Q4_K_M, ~2.2 GB)
make ingest          # index the documents in backend/data/docs
make serve
```

**Or use Ollama** instead of a GGUF file:

```bash
ollama pull phi3:mini
STEM_TUTOR_LLM_PROVIDER=ollama make serve
```

Pre-built `llama-cpp-python` wheels are listed on its
[releases page](https://github.com/abetlen/llama-cpp-python/releases) if a build
from source fails. Run the desktop app with `npm run tauri dev` (needs Rust).

### Command line

```bash
stem-tutor ask -s chem "What is the molar mass of CuSO4·5H2O?"
stem-tutor ask -s cs -m socratic "Why does merge sort need extra memory?"
stem-tutor practice -s chem -n 5          # an auto-graded quiz in the terminal
stem-tutor practice --skill recursion      # practise one skill
stem-tutor progress                        # mastery per skill and what to do next
stem-tutor packs --validate my-pack.json   # check a curriculum pack you wrote
stem-tutor tools     # list built-in and plugin tools
stem-tutor ingest    # re-index documents
```

## Examples

| Question | Answered by |
|---|---|
| What is the molar mass of Ca(OH)2? | `molar_mass` tool, with per-element table |
| Molarity of 10 g NaCl in 500 mL? | `molarity` tool, step by step |
| Time complexity of quicksort? | `complexity` tool |
| Why is phenol acidic? | LLM + citations from your PDFs |
| Quiz me on linked lists | LLM in Quiz mode |

## API

The backend serves interactive docs at `http://127.0.0.1:8123/docs`.

Stream an answer (this is what the UI uses):

```bash
curl -N -X POST http://127.0.0.1:8123/v1/ask/stream \
  -H 'Content-Type: application/json' \
  -d '{"question": "Why is phenol acidic?", "subject": "chem"}'
```

```text
event: start
data: {"route": "llm", "citations": [{"source": "Phenol.pdf", "page": 12, ...}], "conversation_id": null}

event: token
data: {"text": "Phenol"}
...
event: done
data: {"answer": "Phenol is weakly acidic because…", "route": "llm", "latency_ms": 5120.4, "conversation_id": null}
```

Or get the whole answer in one response:

```http
POST /v1/ask
{"question": "Why is phenol acidic?", "subject": "chem", "mode": "explain"}
```

```json
{
  "answer": "Phenol is weakly acidic because…",
  "route": "llm",
  "citations": [{"source": "Phenol.pdf", "page": 7, "chunk_id": "Phenol.pdf::p7::c0", "snippet": "…", "score": 0.0328}],
  "latency_ms": 5120.4
}
```

| Method | Path | Description |
|---|---|---|
| `GET` | `/v1/health` | Model status, index size, version |
| `GET` | `/v1/tools` | Registered tools |
| `POST` | `/v1/ingest` | Re-index `backend/data/docs` |
| `POST` | `/v1/ask` | Ask a question |
| `POST` | `/v1/ask/stream` | Ask a question; stream the answer as SSE |
| `GET` `POST` | `/v1/conversations` | List or start conversations |
| `GET` `PATCH` `DELETE` | `/v1/conversations/{id}` | Read, rename or delete one |
| `GET` | `/v1/conversations/{id}/export` | Download as Markdown |
| `GET` `POST` | `/v1/documents` | List or upload documents (re-indexes) |
| `DELETE` | `/v1/documents/{name}` | Remove a document (re-indexes) |
| `GET` | `/v1/documents/{name}/file` | Open the original file |
| `GET` | `/v1/packs`, `/v1/skills` | Curriculum packs and their skills |
| `POST` | `/v1/quiz` | Get questions for a skill, or a mix of due and weak skills |
| `POST` | `/v1/quiz/answer` | Grade an answer; updates mastery and the review schedule |
| `GET` `DELETE` | `/v1/progress` | Mastery, streak and suggestion; or reset |

Pass `conversation_id` to `/v1/ask` or `/v1/ask/stream` and the backend loads
that chat's history and saves the new exchange.

## Configuration

Set `STEM_TUTOR_*` environment variables or copy `.env.example` to `.env`.
Common ones: `STEM_TUTOR_MODEL_PATH`, `STEM_TUTOR_N_CTX`,
`STEM_TUTOR_LLM_PROVIDER` (`llama_cpp`, `ollama` or `fake`), `STEM_TUTOR_OLLAMA_MODEL`,
`STEM_TUTOR_ENABLE_VECTOR_SEARCH`. The full list is in
[`backend/stem_tutor/config.py`](backend/stem_tutor/config.py).

## Project layout

```
backend/
├── stem_tutor/
│   ├── api/        FastAPI app, /v1 routes, schemas
│   ├── core/       Tutor pipeline, prompts, domain types
│   ├── learning/   Curriculum packs, grading, BKT, FSRS, practice sessions
│   ├── llm/        Provider interface: llama.cpp, Ollama, fake
│   ├── rag/        Chunking, BM25, embeddings, rank fusion
│   ├── storage/    SQLite conversations, learning state, document library
│   ├── tools/      Tool registry; chemistry and CS tools
│   ├── config.py   Settings
│   └── cli.py      stem-tutor command
├── tests/          pytest suite (no model or network needed)
├── data/docs/      Your PDFs, Markdown and text files
└── data/packs/     Your own curriculum packs (optional)
src/                React UI (components/, hooks/, lib/), Vitest tests
src-tauri/          Desktop shell
docs/               Roadmap and architecture
```

## Development

```bash
make check     # ruff, mypy --strict, pytest, ESLint, tsc, Vitest, build: the same as CI
make test
make format
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for adding tools and providers.

## Troubleshooting

| Problem | Fix |
|---|---|
| UI says "Model unavailable" | Check `GET /v1/health`; the `llm.error` field says why |
| `Failed to create llama_context` | Free up RAM (4+ GB needed for a 3.8B Q4 model) or lower `STEM_TUTOR_N_CTX` |
| No citations | Add documents from the Library panel, or put them in `backend/data/docs` and run `stem-tutor ingest` |
| "Can't reach Ollama" | Start it with `ollama serve`; check `STEM_TUTOR_OLLAMA_URL` |
| Upgrading from 0.1 | Re-run `stem-tutor ingest`; the old pickle indexes are no longer read |
