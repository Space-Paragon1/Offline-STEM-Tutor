# Offline STEM Tutor

[![CI](https://github.com/Space-Paragon1/Offline-STEM-Tutor/actions/workflows/ci.yml/badge.svg)](https://github.com/Space-Paragon1/Offline-STEM-Tutor/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Typed](https://img.shields.io/badge/mypy-strict-blue)

An AI tutor for **Computer Science**, **Chemistry**, **Math** and **Physics** that runs entirely on a
student's laptop. No cloud APIs, no internet, no data leaving the device.

![Demo: the tutor works out a force, balances an equation, finds an integral and marks a practice question](docs/images/demo.gif)

*Recorded without a language model: exact tools answer these questions, with their working.*

## Download

| System | How |
|---|---|
| Windows, macOS (Apple Silicon), Debian or Ubuntu | Get the installer from the [latest release](https://github.com/Space-Paragon1/Offline-STEM-Tutor/releases/latest). Nothing else to install. |
| Any, with Python 3.10+ | `pip install stem-tutor`, then `stem-tutor serve` and open the address it shows |

The installers aren't signed yet, so Windows and macOS warn you the first time. The
[quick start](docs/quick-start.md) shows how to open the app anyway, and how to add a language model.

| Draws molecules and names their groups | Tracks what you know, and what to review |
|---|---|
| ![Aspirin's structure with its functional groups, in dark mode](docs/images/molecule.png) | ![Progress page with mastery for five physics skills and a suggested next one](docs/images/progress.png) |

## What it does

- **Local LLM** through llama.cpp (any GGUF model) or Ollama; tested with Phi-3 Mini 3.8B on an 8 GB CPU-only laptop
- **Streams answers token by token** over Server-Sent Events, with a Stop button that frees the model immediately
- **Model manager**: the app recommends a model for your computer, downloads it with a checksum, and switches models without a restart
- **Saved conversations** in SQLite: search back through past chats, export any of them to Markdown
- **Your own library**: drag PDFs into the app, click a citation to open the exact page, and switch off files you don't want searched
- **Renders the notation STEM needs**: LaTeX math, `\ce{}` chemical equations and highlighted code
- **Hybrid retrieval** over your own PDFs and notes: BM25 + embeddings, fused with Reciprocal Rank Fusion, with a link to the source after each sentence it backs
- **Exact tools before the model**: answers are computed, not guessed, and show their working
  - *Math* (SymPy): equations and systems, derivatives, integrals, limits, simplifying and factoring, each checked independently
  - *Chemistry*: equation balancing, limiting reagent and yield, pH, the ideal gas law, molar mass, molarity, drawing molecules and naming their functional groups
  - *Physics*: word problems on motion, forces, energy, heat, waves and circuits, combining up to three formulas with units carried through every step, plus unit conversion
  - *Computer science*: algorithm complexity
- **Model-driven tool calling** for wording the keyword rules miss ("how heavy is a mole of table salt?"): the model picks a tool and fills in its arguments under a JSON grammar, and calls with numbers that aren't in the question are rejected
- **Run Python in the answer**: edit and run any Python example from the chat in a restricted sandbox, with plain-language hints when it fails
- **MCP server**: `stem-tutor mcp` gives Claude Desktop, IDEs and other agents the tutor's tools, library search and code runner
- **Plugin SDK**: add tools as Python packages through entry points, with typed arguments, a contract checker and an [example plugin](examples/plugin-half-life)
- **Four teaching modes**: Explain, Socratic, Hints, Quiz. The server counts Socratic rounds and climbs a five-step hint ladder, so a hint never jumps to the answer
- **Auto-graded practice** from versioned curriculum packs: multiple choice, numeric answers with units and tolerance, and short answers marked against a rubric. Chemistry, math, physics and complexity questions are generated, so practice never runs out
- **Questions on any topic**, written by the local model as validated JSON and cross-checked before you see them
- **Knows what you know**: Bayesian Knowledge Tracing estimates mastery per skill, and FSRS spaced repetition schedules each skill's next review
- **Measured, not assumed**: golden questions score tool routing and retrieval on every pull request ([how](docs/EVALUATION.md)), and `stem-tutor bench` times your computer
- **See how each answer was made**: the steps, passages, exact prompt and speed, from OpenTelemetry traces that never leave the computer
- **Classroom server**: `docker compose up` on one computer, and students use it from any browser on the network, each with their own chats and progress ([guide](docs/CLASSROOM.md))
- **Progress dashboard** with mastery per skill, streaks, reviews due and a suggested next step

> **Status:** version 0.9.2 is out, and installed apps can update themselves. Next on the
> [roadmap](docs/ROADMAP.md): answer quality with real models, signed installers and the launch.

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

## Run it from source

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
make install-full    # adds llama-cpp-python, sentence-transformers and RDKit
make serve
make frontend        # in a second terminal
```

On first start the app offers to download a model that suits your computer's
memory. From the terminal, use `stem-tutor models`. To bring your own, put a
GGUF file in `backend/models/` and choose it under **Models**.

**Or use Ollama** instead of a GGUF file:

```bash
ollama pull phi3:mini
STEM_TUTOR_LLM_PROVIDER=ollama make serve
```

Pre-built `llama-cpp-python` wheels are listed on its
[releases page](https://github.com/abetlen/llama-cpp-python/releases) if a build
from source fails.

**Desktop app** (needs [Rust](https://www.rust-lang.org/tools/install)): `npm run tauri dev` uses the
backend from `make serve`. `npm run desktop:build` makes an installer with its own Python
and backend inside.

### Command line

```bash
stem-tutor ask -s chem "What is the molar mass of CuSO4·5H2O?"
stem-tutor ask -s cs -m socratic "Why does merge sort need extra memory?"
stem-tutor practice -s chem -n 5          # an auto-graded quiz in the terminal
stem-tutor practice --skill recursion      # practise one skill
stem-tutor progress                        # mastery per skill and what to do next
stem-tutor packs --validate my-pack.json   # check a curriculum pack you wrote
stem-tutor tools --check                   # list tools, checking each against the plugin contract
stem-tutor tools --call ph --args '{"concentration": 0.1, "species": "acetic acid"}'
stem-tutor mcp                             # serve the tools to MCP clients over stdio
stem-tutor ingest                          # re-index documents
stem-tutor models                          # list, download and choose language models
stem-tutor eval                            # score the tutor on golden questions
stem-tutor bench                           # measure speed and memory on this computer
```

### Use it from Claude Desktop or another MCP client

`stem-tutor mcp` speaks the [Model Context Protocol](https://modelcontextprotocol.io)
on stdio. Add it to your client's configuration, for example Claude Desktop's
`claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "stem-tutor": { "command": "stem-tutor", "args": ["mcp"] }
  }
}
```

The client then gets every exact tool (with JSON Schemas), `search_library`
over your own documents and `run_python`. Use the full path to `stem-tutor`
inside your virtual environment if it isn't on the client's `PATH`.

## Examples

| Question | Answered by |
|---|---|
| What is the molar mass of Ca(OH)2? | `molar_mass` tool, with per-element table |
| Molarity of 10 g NaCl in 500 mL? | `molarity` tool, step by step |
| Balance KMnO4 + HCl -> KCl + MnCl2 + H2O + Cl2 | `balance_equation` tool: 2, 16, 2, 2, 8, 5 |
| pH of 0.1 M acetic acid? | `ph` tool: exact quadratic, with the 5% check |
| Volume of 16 g of O2 at STP? | `ideal_gas` tool, with unit conversions |
| Limiting reagent for N2 + H2 -> NH3 with 28 g N2 and 5 g H2? | `limiting_reagent` tool: H2, 28.16 g of NH3 |
| Draw the structure of aspirin | `structure` tool: drawing, C9H8O4, carboxylic acid + ester (needs `[structures]`) |
| Time complexity of quicksort? | `complexity` tool |
| Solve x^2 - 5x + 6 = 0 | `solve_equation` tool: discriminant, factoring, check |
| Integral of sin(x) from 0 to pi? | `integrate` tool: 2, confirmed numerically |
| How heavy is one mole of table salt? | The model calls `molar_mass(formula="NaCl")` |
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
data: {"route": "llm", "citations": [{"source": "Phenol.pdf", "page": 12, ...}], "conversation_id": null, "suggested_subject": null}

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
| `GET` | `/v1/models` | Models you can download or use, and download progress |
| `POST` `DELETE` | `/v1/models/download` | Start or pause a download |
| `POST` | `/v1/models/activate` | Switch to an installed model |
| `DELETE` | `/v1/models/{filename}` | Delete a model file |
| `GET` `POST` | `/v1/conversations` | List or start conversations |
| `GET` `PATCH` `DELETE` | `/v1/conversations/{id}` | Read, rename or delete one |
| `GET` | `/v1/conversations/{id}/export` | Download as Markdown |
| `GET` `POST` | `/v1/documents` | List or upload documents (re-indexes) |
| `PATCH` `DELETE` | `/v1/documents/{name}` | Switch a document on or off; remove it (re-indexes) |
| `GET` | `/v1/documents/progress` | How far indexing has got |
| `GET` | `/v1/documents/{name}/file` | Open the original file |
| `GET` | `/v1/packs`, `/v1/skills` | Curriculum packs and their skills |
| `POST` | `/v1/quiz` | Get questions for a skill, or a mix of due and weak skills |
| `POST` | `/v1/quiz/write` | Have the model write questions on any topic |
| `POST` | `/v1/quiz/answer` | Grade an answer; updates mastery and the review schedule |
| `GET` | `/v1/structures.svg` | Draw a molecule from SMILES |
| `GET` `DELETE` | `/v1/progress` | Mastery, streak and suggestion; or reset |
| `GET` | `/v1/tools` | Tools with the JSON Schema of their arguments |
| `POST` | `/v1/tools/{name}/call` | Run one tool with typed arguments |
| `GET` | `/v1/traces`, `/v1/traces/{id}` | How recent answers were made (kept in memory) |
| `POST` | `/v1/run` | Run Python in the sandbox; returns output and an explanation |

Pass `conversation_id` to `/v1/ask` or `/v1/ask/stream` and the backend loads
that chat's history and saves the new exchange.

## Configuration

Set `STEM_TUTOR_*` environment variables or copy `.env.example` to `.env`.
Common ones: `STEM_TUTOR_MODEL_PATH`, `STEM_TUTOR_N_CTX`,
`STEM_TUTOR_LLM_PROVIDER` (`llama_cpp`, `ollama` or `fake`), `STEM_TUTOR_OLLAMA_MODEL`,
`STEM_TUTOR_ENABLE_VECTOR_SEARCH`. A model set this way overrides the one
chosen in the app. The full list is in
[`backend/stem_tutor/config.py`](backend/stem_tutor/config.py).

## Project layout

```
backend/
├── stem_tutor/
│   ├── api/        FastAPI app, /v1 routes, schemas
│   ├── core/       Tutor pipeline, prompts, domain types
│   ├── evals/      Golden questions, metrics and benchmarks
│   ├── learning/   Curriculum packs, grading, BKT, FSRS, practice sessions
│   ├── llm/        Provider interface: llama.cpp, Ollama, fake
│   ├── mcp/        Model Context Protocol server (stdio)
│   ├── models/     Model catalogue, downloads and switching
│   ├── rag/        Chunking, BM25, embeddings, rank fusion
│   ├── runner/     Sandboxed Python runner and error explanations
│   ├── storage/    SQLite conversations, learning state, document library
│   ├── tools/      Tool contract and registry; chemistry, math, physics and CS tools
│   ├── config.py   Settings
│   └── cli.py      stem-tutor command
├── tests/          pytest suite (no model or network needed)
├── data/docs/      Your PDFs, Markdown and text files
└── data/packs/     Your own curriculum packs (optional)
examples/           Example tool plugin (a template for your own)
src/                React UI (components/, hooks/, lib/), Vitest tests
e2e/                Playwright browser and accessibility tests
src-tauri/          Desktop shell
docs/               Roadmap, architecture, evaluation, plugin and release guides
```

## Development

```bash
make check     # ruff, mypy --strict, pytest, ESLint, tsc, Vitest, build
make e2e       # browser and accessibility tests, in your installed Chrome
make test
make format
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for adding tools and providers.

## Troubleshooting

| Problem | Fix |
|---|---|
| UI says "Model unavailable" | Open **Models** and download or choose one. Otherwise check `GET /v1/health`; the `llm.error` field says why |
| `Failed to create llama_context` | Free up RAM (4+ GB needed for a 3.8B Q4 model) or lower `STEM_TUTOR_N_CTX` |
| No citations | Add documents from the Library panel, or put them in `backend/data/docs` and run `stem-tutor ingest` |
| "Can't reach Ollama" | Start it with `ollama serve`; check `STEM_TUTOR_OLLAMA_URL` |
| Upgrading from 0.1 | Re-run `stem-tutor ingest`; the old pickle indexes are no longer read |

## License

[MIT](LICENSE)
