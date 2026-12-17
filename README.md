# Offline STEM Tutor

[![CI](https://github.com/Space-Paragon1/Offline-STEM-Tutor/actions/workflows/ci.yml/badge.svg)](https://github.com/Space-Paragon1/Offline-STEM-Tutor/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Typed](https://img.shields.io/badge/mypy-strict-blue)

An AI tutor for **Computer Science** and **Chemistry** that runs entirely on a
student's laptop. No cloud APIs, no internet, no data leaving the device.

- **Local LLM** (any GGUF model through llama.cpp; tested with Phi-3 Mini 3.8B on an 8 GB CPU-only laptop)
- **Hybrid retrieval** over your own PDFs and notes: BM25 + embeddings, fused with Reciprocal Rank Fusion, with citations
- **Exact tools before the model**: molar mass, molarity and algorithm complexity are computed, not guessed, and show their working
- **Plugin system**: add tools as Python packages through entry points
- **Four teaching modes**: Explain, Socratic, Hints, Quiz

> **Status:** Phase 1 (Foundations) of the [roadmap](docs/ROADMAP.md) is done.
> Next up: token streaming, an Ollama provider and a model manager.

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

Requires Python 3.10+ and Node.js 18+.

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

Pre-built `llama-cpp-python` wheels are listed on its
[releases page](https://github.com/abetlen/llama-cpp-python/releases) if a build
from source fails. Run the desktop app with `npm run tauri dev` (needs Rust).

### Command line

```bash
stem-tutor ask -s chem "What is the molar mass of CuSO4·5H2O?"
stem-tutor ask -s cs -m socratic "Why does merge sort need extra memory?"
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

```http
POST /v1/ask
{"question": "Why is phenol acidic?", "subject": "chem", "mode": "explain", "history": []}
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

## Configuration

Set `STEM_TUTOR_*` environment variables or copy `.env.example` to `.env`.
Common ones: `STEM_TUTOR_MODEL_PATH`, `STEM_TUTOR_N_CTX`,
`STEM_TUTOR_LLM_PROVIDER` (`llama_cpp` or `fake`),
`STEM_TUTOR_ENABLE_VECTOR_SEARCH`. The full list is in
[`backend/stem_tutor/config.py`](backend/stem_tutor/config.py).

## Project layout

```
backend/
├── stem_tutor/
│   ├── api/        FastAPI app, /v1 routes, schemas
│   ├── core/       Tutor pipeline, prompts, domain types
│   ├── llm/        Provider interface: llama.cpp, fake
│   ├── rag/        Chunking, BM25, embeddings, rank fusion
│   ├── tools/      Tool registry; chemistry and CS tools
│   ├── config.py   Settings
│   └── cli.py      stem-tutor command
├── tests/          pytest suite (no model or network needed)
└── data/docs/      Your PDFs, Markdown and text files
src/                React UI
src-tauri/          Desktop shell
docs/               Roadmap and architecture
```

## Development

```bash
make check     # ruff, mypy --strict, pytest, frontend build: the same as CI
make test
make format
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for adding tools and providers.

## Troubleshooting

| Problem | Fix |
|---|---|
| UI says "Model unavailable" | Check `GET /v1/health`; the `llm.error` field says why |
| `Failed to create llama_context` | Free up RAM (4+ GB needed for a 3.8B Q4 model) or lower `STEM_TUTOR_N_CTX` |
| No citations | Put documents in `backend/data/docs` and run `stem-tutor ingest` |
| Upgrading from 0.1 | Re-run `stem-tutor ingest`; the old pickle indexes are no longer read |
