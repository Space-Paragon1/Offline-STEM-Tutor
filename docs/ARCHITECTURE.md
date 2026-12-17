# Architecture

Offline STEM Tutor is a desktop app (Tauri + React) talking to a local Python
service (FastAPI). Nothing leaves the machine: the language model, embeddings
and documents are all local.

```mermaid
flowchart LR
    UI["React UI<br/>(Tauri window or browser)"] -- "HTTP /v1" --> API["FastAPI<br/>stem_tutor.api"]
    API --> T["Tutor pipeline<br/>stem_tutor.core.tutor"]
    T -- "1. match?" --> TR["Tool registry<br/>molar mass · molarity · complexity · plugins"]
    T -- "2. retrieve" --> R["Hybrid retriever<br/>BM25 + vectors, RRF"]
    T -- "3. generate" --> L["LLM provider<br/>llama.cpp · fake"]
    R --- IDX[("data/index<br/>chunks.jsonl · embeddings.npy")]
    IDX -. "stem-tutor ingest" .- DOCS[("data/docs<br/>PDF · MD · TXT")]
```

## The answer pipeline

Every question goes through `Tutor.ask` in `stem_tutor/core/tutor.py`:

1. **Tools first.** The `ToolRegistry` asks each tool for the question's subject
   whether it `matches`. The first match answers deterministically and the LLM is
   never called. This is why "molar mass of CuSO4·5H2O" is instant and exact.
2. **Retrieve.** Otherwise the `HybridRetriever` runs BM25 and (if installed)
   vector search, then fuses the two ranked lists with Reciprocal Rank Fusion.
3. **Generate.** `build_prompt` assembles the system prompt for the subject, the
   instructions for the teaching mode, the retrieved context (clearly marked as
   reference material, not instructions), recent history and the question. The
   `LLMProvider` generates the answer.

Every response carries a `route` (`tool:<name>`, `llm` or `error`) and
`latency_ms`, so the UI can show where an answer came from and evals can measure
routing accuracy.

## Package layout

```
backend/stem_tutor/
├── api/            FastAPI app factory, routes (/v1), request/response schemas
├── core/           Domain types, prompts, and the Tutor pipeline
├── llm/            LLMProvider protocol; llama.cpp and fake implementations
├── rag/            Chunking, BM25, embeddings, hybrid retrieval with RRF
├── tools/          Tool protocol + registry; chemistry and CS tools
├── config.py       Settings from STEM_TUTOR_* environment variables
└── cli.py          stem-tutor serve | ingest | ask | tools
```

Dependencies point inward: `api` → `core` → (`llm`, `rag`, `tools`). The core never
imports FastAPI, so the same pipeline powers the HTTP API, the CLI and the tests.

## Design decisions

**Protocols for extension points.** `Tool`, `LLMProvider` and `Encoder` are
`typing.Protocol`s. Adding an Ollama provider or a physics tool means writing one
class; nothing in the core changes.

**Plugins via entry points.** Tools are discovered from the
`stem_tutor.tools` entry-point group, which is also how the built-ins register.
A plugin that fails to import is logged and skipped rather than crashing the
server.

**Thread-safe model access.** `llama_cpp.Llama` is not thread-safe and FastAPI
runs sync endpoints in a thread pool, so `LlamaCppProvider` serialises loading
and generation with a lock. The model loads in a background thread at startup so
`/v1/health` and tool answers work immediately.

**Graceful degradation.** Missing model file, missing `llama-cpp-python`, or
missing `sentence-transformers` never crash the app. Tools keep working,
retrieval falls back to BM25, and `/v1/health` explains what is missing.

**No pickles.** BM25 is rebuilt from `chunks.jsonl` at startup (milliseconds for a
textbook) and embeddings are stored as `.npy` with `allow_pickle=False`. Loading
a tampered index file cannot execute code.

**Atomic re-indexing.** `HybridRetriever.rebuild` builds new indexes off to the
side and swaps them in with a single assignment, so a question asked during
`/v1/ingest` sees either the old index or the new one, never a mix.

**Testable without a model.** `FakeProvider` and a hash-based test encoder let
the whole stack, HTTP included, run in CI in under a second with no downloads.

## Configuration

All settings live in `stem_tutor/config.py` and can be set through environment
variables with the `STEM_TUTOR_` prefix or a `.env` file. The most useful ones:

| Variable | Default | Purpose |
|---|---|---|
| `STEM_TUTOR_LLM_PROVIDER` | `llama_cpp` | `fake` runs without a model |
| `STEM_TUTOR_MODEL_PATH` | `backend/models/model.gguf` | GGUF file to load |
| `STEM_TUTOR_N_CTX` | `2048` | Context window |
| `STEM_TUTOR_ENABLE_VECTOR_SEARCH` | `true` | Turn off to use BM25 only |
| `STEM_TUTOR_EMBEDDING_MODEL` | `all-MiniLM-L6-v2` | sentence-transformers model |
| `STEM_TUTOR_RETRIEVAL_TOP_K` | `3` | Chunks put in the prompt |
| `STEM_TUTOR_DATA_DIR` | `backend/data` | Holds `docs/` and `index/` |

## API

Interactive docs are served at `http://127.0.0.1:8123/docs` while the backend runs.

| Method | Path | Description |
|---|---|---|
| `GET` | `/v1/health` | Version, model status, index size, tool count |
| `GET` | `/v1/tools` | Registered tools and their subjects |
| `POST` | `/v1/ingest` | Re-index `data/docs` |
| `POST` | `/v1/ask` | Ask a question; returns answer, route, citations, latency |
