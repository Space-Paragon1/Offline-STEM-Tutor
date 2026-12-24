# Architecture

Offline STEM Tutor is a desktop app (Tauri + React) talking to a local Python
service (FastAPI). Nothing leaves the machine: the language model, embeddings
and documents are all local.

```mermaid
flowchart LR
    UI["React UI<br/>(Tauri window or browser)"] -- "HTTP /v1 + SSE" --> API["FastAPI<br/>stem_tutor.api"]
    API --> DB[("tutor.db<br/>SQLite conversations")]
    API --> T["Tutor pipeline<br/>stem_tutor.core.tutor"]
    T -- "1. match, or chosen by the model?" --> TR["Tool registry<br/>math · balance · pH · gas law · molar mass · molarity · physics · units · complexity · plugins"]
    T -- "2. retrieve" --> R["Hybrid retriever<br/>BM25 + vectors, RRF"]
    T -- "3. generate" --> L["LLM provider<br/>llama.cpp · Ollama · fake"]
    R --- IDX[("data/index<br/>chunks.jsonl · embeddings.npy")]
    IDX -. "stem-tutor ingest" .- DOCS[("data/docs<br/>PDF · MD · TXT")]
```

## The answer pipeline

Every question goes through `Tutor.stream` in `stem_tutor/core/tutor.py`
(`Tutor.ask` just collects the stream):

1. **Tools first.** The `ToolRegistry` asks each tool for the question's subject
   whether it `matches`. The first match answers deterministically and the LLM is
   never called. This is why "molar mass of CuSO4·5H2O" is instant and exact.
2. **Retrieve.** Otherwise the `HybridRetriever` runs BM25 and (if installed)
   vector search, then fuses the two ranked lists with Reciprocal Rank Fusion.
3. **Generate.** `build_prompt` assembles the system prompt for the subject, the
   instructions for the teaching mode, the retrieved context (clearly marked as
   reference material, not instructions), recent history and the question. The
   `LLMProvider` streams the answer token by token.

Every response carries a `route` (`tool:<name>`, `llm`, `hint:2/5`, `socratic:1/4`, `error`, or `stopped`
when the user cancels) and `latency_ms`, so the UI can show where an answer came
from and evals can measure routing accuracy.

## Streaming

`Tutor.stream` yields typed events: `StartEvent` (route and citations, sent
before the first token so the UI can show sources straight away), then
`TokenEvent`s, an optional `ErrorEvent`, and a final `DoneEvent` with the full
answer. That answer replaces the tokens: it can also contain citations (see below).
A tool answer is the same sequence with a single token, so clients have
one code path.

```mermaid
sequenceDiagram
    participant UI
    participant API as /v1/ask/stream
    participant W as Worker thread
    participant LLM
    UI->>API: POST question
    API->>W: start Tutor.stream()
    W-->>API: start (route, citations)
    API-->>UI: event: start
    loop each token
        LLM-->>W: token
        W-->>API: queue.put (call_soon_threadsafe)
        API-->>UI: event: token
    end
    W-->>API: done
    API-->>UI: event: done
    Note over API: saves the exchange to SQLite
```

Generation is blocking C code, so it runs in a worker thread that hands events
to the async endpoint through an `asyncio.Queue`. When the client disconnects
(the Stop button aborts the fetch), the endpoint sets a stop flag; the worker
closes the generator, which ends the `with closing(...)` block around the
provider stream, and llama.cpp releases its lock immediately rather than after
finishing the answer nobody is reading. The partial answer is saved with route
`stopped`, so the conversation shows what the student saw.

## Citations in the text

Small models don't write `[Source N]`, whatever the prompt says, so
`core/citing.py` adds it once the answer is complete. It compares each sentence with
each sentence of the passages the model was given, and cites a passage only if:

- it has at least 60% of the sentence's meaningful words, and at least three of them;
- at least two of those aren't just the question repeated;
- it has every number in the sentence;
- neither says "not", or the opposite word ("more" for "fewer"), where the other doesn't.

Otherwise there is no citation: a missing one costs less than a wrong one. Words are
compared, not meaning, so a citation says where to check a sentence, not that it is true.
[EVALUATION.md](EVALUATION.md) has the scores. If the model does cite, its citations are
kept, except those of sources that don't exist. They are removed from the history sent
with the next question, whose sources are numbered anew.

## Hints and Socratic mode

A small model can't be trusted to remember how many hints it has given, so
`core/tutoring.py` keeps count. Hints climb five steps (nudge, key idea, first
step, almost there, full solution) and Socratic mode asks questions for three
rounds before answering. Asking for another hint moves up a step, trying an
answer stays on it, asking for the solution jumps to the end, and a new problem
starts again. These are text rules, so an unusual phrasing can be misread; the
buttons under each answer send wording that always works.

The step is saved with the conversation (`tutoring_state`). Clients that send
their own history instead get the same result by replaying it. When a tool
knows the exact answer, the model sees it as a private reference to steer by,
and the student gets it on the last step. If the model fails, the step isn't
used up.

## Models

`models/` downloads GGUF files and switches between them:

- **A fixed catalogue.** The API accepts a catalogue id, never a URL. Each entry
  pins one file at one commit with its size and SHA-256, under a licence that
  allows any use.
- **Safe downloads.** HTTPS only, including redirects. Data goes to a `.part`
  file that a later attempt resumes, and it becomes a model only once the
  checksum matches.
- **Switching** loads the new model in the background while the old one keeps
  answering. The choice is kept in `data/model.json`; `STEM_TUTOR_MODEL_PATH` or
  `STEM_TUTOR_OLLAMA_MODEL`, when set, wins at startup.

## Practice and the student model

```mermaid
flowchart LR
    P[("Curriculum packs<br/>JSON, versioned")] --> B[QuestionBank]
    G["Generators<br/>molar mass · molarity · complexity"] --> B
    B -- "quiz()" --> Q[Questions without answers]
    A[Student answer] --> GR["grade()<br/>choice · numeric + units · rubric"]
    GR --> BKT["BKT<br/>P(skill known)"]
    GR --> F["FSRS<br/>stability, difficulty, next review"]
    BKT --> S[("skill_state<br/>attempts")]
    F --> S
    S --> PR["progress()<br/>mastery · streak · due · suggestion"]
```

**Questions.** Skills and written questions come from curriculum packs: JSON
validated by pydantic models when loaded, so a broken pack is reported and
skipped, never half-loaded. Generators add unlimited questions for skills
whose answers can be computed. A generated question's id encodes its parameters
(`gen:molarity:NaCl:10:500`), so grading rebuilds the question and recomputes
the answer with the same tools the chat uses; nothing needs to be stored, and
the client never sees an answer before it submits.

**Questions written by the model** (`learning/writer.py`) cover any topic. The
reply is constrained to a JSON Schema and validated, then checked: the model
answers its own multiple-choice question again without seeing the key, and a
short answer's sample must pass its own rubric. Anything that fails is dropped
after one retry. The model can still agree with its own mistake, so these
questions are labelled and never change mastery.

**Pack notes.** A pack can bundle documents. They are written to
`data/pack-docs/`, indexed with the student's files, and searched only for the
pack's own subjects.

**Grading** is deterministic and never calls the model. Numeric answers are
parsed from free text (`2.5 × 10⁻³ M`, `500 mM`), converted to the expected
unit, and checked against a relative or absolute tolerance; answers in the
wrong kind of unit are marked wrong with a clear reason. Short answers are
marked against a weighted rubric of key ideas, with feedback naming what's
missing. A keyword rubric can't follow negation, but it is fast, explainable
and never hallucinates a grade.

**Mastery** uses Bayesian Knowledge Tracing. After each answer, Bayes' rule
updates P(skill is known) allowing for lucky guesses and careless slips, then
adds a chance of learning from the attempt. The guess rate depends on the
question kind (25% for four options, lower for typed answers) and is kept high
enough that mastery (95%) needs three or four correct answers in a row.

**Reviews** use FSRS-4.5 with its default parameters. Each skill has a
stability (days until recall falls to 90%) and a difficulty. A wrong answer is
rated *Again*, partial credit *Hard* and a correct answer *Good*; the next
review is scheduled for when predicted recall drops to 90%. Due skills come
first in the smart mix and in the dashboard's suggestion.

## Tools, typed calls and MCP

```mermaid
flowchart LR
    Q[Chat question] -- "matches() → run()" --> R[ToolRegistry]
    H["POST /v1/tools/{name}/call"] -- "call(name, args)" --> R
    M["MCP client<br/>tools/call"] -- "call(name, args)" --> R
    R --> T["Tool<br/>built-in or plugin"]
    T --> A["ToolResult<br/>Markdown answer + data"]
```

A tool has two ways in. Chat sends free text: `matches()` decides whether the
tool applies and `run()` reads the numbers out of the question. Programs send
typed arguments: `ToolRegistry.call()` validates them against the tool's
pydantic `args_model` and calls `invoke()`. Built-in tools parse free text into
the same argument model and then call `invoke()`, so both paths share one
solver and can't drift apart. The schemas are what `GET /v1/tools` and the MCP
server publish, and what the model fills in when it chooses a tool.

**The MCP server** (`stem_tutor/mcp/server.py`) is a small JSON-RPC 2.0
implementation of MCP's `tools` capability over stdio, with no SDK dependency:
`initialize` (with protocol version negotiation), `ping`, `tools/list` and
`tools/call`. Results carry the Markdown answer as text and the tool's `data`
as `structuredContent`. Bad arguments come back as a tool result with
`isError: true`, so a calling model can read the message and fix its call;
unknown tools and methods are JSON-RPC errors. Logs go to stderr, because
stdout carries only protocol messages; a test runs the real process to check
exactly that.

### Letting the model choose

Keyword rules are instant but only know the phrasings we thought of.
`core/tool_calling.py` lets the model pick instead, and
`STEM_TUTOR_TOOL_ROUTING` decides when:

| Setting | Behaviour |
|---|---|
| `keywords` | Rules only; the model never chooses |
| `hybrid` (default) | Rules first. The model is asked when no rule matched and the question has something to compute with, or when a rule matched but the tool lacked an input |
| `model` | The model first, rules as the fallback |

The extra model call costs seconds on a slow CPU, which is why `hybrid` skips
it for questions like "Explain recursion". It also only runs in Explain mode:
a hint shouldn't jump to the answer.

Small models are unreliable, so the reply isn't trusted:

1. **Constrained output.** The tools' JSON Schemas become a llama.cpp grammar
   or Ollama `format`, so the reply is one listed tool or `none`.
2. **Validation.** `ToolRegistry.call()` checks the arguments. One retry, with
   the error message, is allowed.
3. **Grounding.** Every quantity in the arguments must appear in the question or
   the last few messages. An invented "500 mL", or a unit the model converted
   itself, rejects the call. Subscripts and charges in formulas are exempt,
   because naming NaCl or H2O is what the model is for.
4. **Disclosure.** The answer opens with how the question was read.

A rejected call falls through to the normal answer path. Retrieved documents are
never part of the choosing prompt, so text in an uploaded file can't trigger a
tool. Grounding can't catch a wrong formula for a named substance; the
disclosure line is there so the student can.

### Math

`tools/mathematics/` wraps SymPy with two safeguards:

- **No `eval`.** SymPy's `sympify` and `parse_expr` evaluate their input as
  Python. `parser.py` is a recursive-descent parser that builds expressions
  only from a fixed list of functions, and refuses huge powers and factorials.
- **A process that can be stopped.** Some integrals run for minutes, and a
  thread can't be cancelled. `client.py` keeps one worker process, talks to it
  in JSON lines, and kills it after 10 seconds; the next request starts a new
  one. It starts on first use, so SymPy's import time and memory cost nothing
  until someone asks for math.

`engine.py` checks results a second way before showing them: roots by
substitution, antiderivatives by differentiating, definite integrals by
numerical integration when that converges.

### Physics

`tools/physics/` answers word problems in three steps:

1. **Read.** `reading.py` finds each value with its unit, what it stands for, and the one
   thing asked. "From rest" means u = 0, and "dropped" means a = g.
2. **Solve.** `solver.py` looks for the shortest chain of formulas, at most three, that
   leads from the known values to the answer.
3. **Show.** Each rearranged formula is written once, in `formulas.py`. The number, the
   unit and the working all come from that one expression.

A wrong answer stated with confidence is worse than none, so the solver gives up easily:

- Values carry their dimensions through the arithmetic (`units.py`). A formula used wrongly
  gives an error or the wrong kind of unit, never a plausible number.
- Every value in the question must be used. A number left over usually means the question
  was misread.
- If several equally short chains exist, they must agree.
- Words for things the formulas leave out, such as friction, slopes, angles and collisions,
  stop it, unless the question says to ignore them.

Those questions go to the model. `tests/test_physics.py` lists questions it must decline next
to the ones it must solve.

## Traces and evaluation

Each answer is one OpenTelemetry trace with spans for `tools`, `retrieve` and
`llm.generate`. `tracing.py` keeps the newest 50 in memory for the app's "How this
was answered" panel and `GET /v1/traces`. Its tracer provider has no exporter and
isn't registered globally, so neither another library nor an `OTEL_*` variable can
send the traces anywhere.

Parents are passed explicitly instead of through the current context, because a
streamed answer is a generator that may resume on another thread.

The `done` event carries the `trace_id`. It isn't saved with the chat, so the panel
appears only on answers from the current session.

`stem_tutor/evals` scores the same `Tutor` on golden questions. See
[EVALUATION.md](EVALUATION.md).

## The code runner

`POST /v1/run`, the Run button and the `run_python` MCP tool all use
`stem_tutor/runner/sandbox.py`. Each run gets a fresh temporary folder and a new
interpreter (`python -I -B`, so no environment variables, user site-packages
or script-folder imports), started in its own process group with an empty
environment. `_guard.py` runs first inside that interpreter:

- **Resource limits** (`resource.setrlimit`): CPU time, file size (which also
  caps output, because stdout is a file), no core dumps; address space on
  Linux; no new processes on macOS. The parent also enforces a wall-clock
  timeout and kills the whole process group.
- **An audit hook** (PEP 578) refuses sockets, subprocesses, `exec`/`fork`/
  `spawn`, `ctypes`, writing or deleting files outside the run's folder, and
  reading files outside that folder and Python's own libraries.

Tracebacks are trimmed to the student's own frames, and
`runner/explain.py` turns the final exception into a hint (an off-by-one
`IndexError`, adding text to a number, a missing colon) without calling the
model.

This protects against mistakes, not attackers. Audit hooks are a monitoring
tool rather than a security boundary, and Python code that sets out to escape
an in-process hook can. The runner is meant for a student running code from
their own tutor on their own computer. Running code from untrusted users would
need OS-level isolation (a container, gVisor, or a WebAssembly build of Python),
which the roadmap lists as future work.

## Package layout

```
backend/stem_tutor/
├── api/            FastAPI app factory, routes (/v1), request/response schemas
├── core/           Domain types, prompts, and the Tutor pipeline
├── learning/       Packs, question generators, grading, BKT, FSRS, Learning service
├── llm/            LLMProvider protocol; llama.cpp, Ollama and fake implementations
├── mcp/            Model Context Protocol server over stdio
├── models/         Model catalogue, verified downloads, switching
├── rag/            Chunking, BM25, embeddings, hybrid retrieval with RRF
├── runner/         Sandboxed Python runner, guard script, error explanations
├── storage/        SQLite conversations and learning state; document library on disk
├── tools/          Tool protocol, registry, contract checks; chemistry, math, physics and CS tools
├── config.py       Settings from STEM_TUTOR_* environment variables
└── cli.py          stem-tutor serve | ingest | ask | practice | progress | packs | tools | models | mcp
```

Dependencies point inward: (`api`, `mcp`) → (`core`, `learning`, `runner`) → (`llm`, `rag`, `tools`). The core never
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

**Plain SQLite for history.** Conversations use the standard library's
`sqlite3` with WAL mode and one short-lived connection per operation, which is
safe across FastAPI's thread pool without an ORM. Deleting a conversation
cascades to its messages through a foreign key.

**Untrusted uploads.** `DocumentLibrary` reduces each upload's name to a plain
file name, accepts only PDF, Markdown and text, enforces a size limit, and
checks that the resolved path is inside the documents folder before reading,
writing or deleting. Files are written to a temporary name and renamed, so a
failed upload never leaves half a PDF in the index.

**The desktop app carries a whole Python.** `scripts/bundle_backend.py` puts a
self-contained build with the backend into the app. PyInstaller would be the usual
choice, but the math tools and the code runner start `sys.executable` with their own
flags, and students' programs may import any of the standard library. The shell
(`src-tauri/src/lib.rs`) picks a free port and tells the page its address. It holds the
backend's standard input open, and the backend stops when that closes, so nothing is left
running even if the app crashes.

**Updates are the student's choice.** The shell reads the newest release's `latest.json`
(`src-tauri/src/updates.rs`), and the page asks before anything is downloaded. Being offline
is normal, so a failed look at startup says nothing. The page can only ask the shell to look
or to install: the address and the public key are fixed when the app is built, and a package
with a wrong signature is rejected. The backend stops first, because Windows can't replace
files in use. A build without a key has no updates at all.

**Ollama without a client library.** `OllamaProvider` talks to Ollama's HTTP API
with `urllib` and parses its newline-delimited JSON stream, so it adds no
dependency.

**Models get a chat message.** Instruction-tuned models are trained on
conversations in their own template, and continue bare text instead of answering
it. Both providers send the prompt as one user message (`llm/chat.py`), and
llama.cpp or Ollama applies the template stored with the model. The rules aren't
a separate system message because some templates drop or reject one.

**Testable without a model.** `FakeProvider` and a hash-based test encoder let
the whole stack, HTTP included, run in CI in under a second with no downloads.

## Configuration

All settings live in `stem_tutor/config.py` and can be set through environment
variables with the `STEM_TUTOR_` prefix or a `.env` file. The most useful ones:

| Variable | Default | Purpose |
|---|---|---|
| `STEM_TUTOR_LLM_PROVIDER` | `llama_cpp` | `ollama`, or `fake` to run without a model |
| `STEM_TUTOR_OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama server |
| `STEM_TUTOR_OLLAMA_MODEL` | `phi3:mini` | Ollama model name |
| `STEM_TUTOR_MODEL_PATH` | `backend/models/model.gguf` | GGUF file to load; its folder holds downloaded models |
| `STEM_TUTOR_N_CTX` | `2048` | Context window |
| `STEM_TUTOR_ENABLE_VECTOR_SEARCH` | `true` | Turn off to use BM25 only |
| `STEM_TUTOR_EMBEDDING_MODEL` | `all-MiniLM-L6-v2` | sentence-transformers model |
| `STEM_TUTOR_PROMPT_VERSION` | `v2` | Prompt wording: `v2`, or the longer original `v1` |
| `STEM_TUTOR_CITE_SOURCES` | `true` | Mark which source each generated sentence matches |
| `STEM_TUTOR_CLASSROOM` | `false` | Many students on one server; see [CLASSROOM.md](CLASSROOM.md) |
| `STEM_TUTOR_UI_DIR` | in the package | The built web app, served at `/` when it exists |
| `STEM_TUTOR_ENABLE_TRACING` | `true` | Keep recent traces in memory |
| `STEM_TUTOR_RETRIEVAL_TOP_K` | `3` | Chunks put in the prompt |
| `STEM_TUTOR_DATA_DIR` | `backend/data` | Holds `docs/`, `index/`, `packs/` and `tutor.db`. `~/.stem-tutor/data` when installed with pip |
| `STEM_TUTOR_MAX_UPLOAD_MB` | `50` | Largest document the library accepts |
| `STEM_TUTOR_ENABLE_PACK_DOCUMENTS` | `true` | Add curriculum packs' notes to the library |
| `STEM_TUTOR_TOOL_ROUTING` | `hybrid` | Who picks a tool: `keywords`, `hybrid` or `model` |
| `STEM_TUTOR_ENABLE_CODE_RUNNER` | `true` | The Run button, `POST /v1/run` and the `run_python` MCP tool |
| `STEM_TUTOR_RUN_TIMEOUT` | `5` | Seconds before a program is stopped |
| `STEM_TUTOR_RUN_MEMORY_MB` | `512` | Memory limit for programs (Linux only) |

## API

Interactive docs are served at `http://127.0.0.1:8123/docs` while the backend runs.

| Method | Path | Description |
|---|---|---|
| `GET` | `/v1/health` | Version, model status, index size, tool count, whether the code runner is on |
| `GET` | `/v1/tools` | Registered tools, their subjects and the JSON Schema of their arguments |
| `POST` | `/v1/tools/{name}/call` | Run a tool with typed `arguments`; returns the answer and `data` |
| `POST` | `/v1/run` | Run Python in the sandbox; output, error (type, message, line) and a hint |
| `POST` | `/v1/ingest` | Re-index `data/docs` |
| `POST` | `/v1/ask` | Ask a question; returns answer, route, citations, latency |
| `POST` | `/v1/ask/stream` | Same, streamed as SSE events `start`, `token`, `error`, `done` |
| `GET` | `/v1/models` | Catalogue and installed models, memory, download progress |
| `POST` `DELETE` | `/v1/models/download` | Start (by catalogue `id`) or pause a download |
| `POST` | `/v1/models/activate` | Switch to an installed `filename` |
| `DELETE` | `/v1/models/{filename}` | Delete a model that isn't in use |
| `GET` | `/v1/structures.svg` | Drawing for a `smiles` string |
| `GET` `POST` | `/v1/conversations` | List recent conversations, or start one |
| `GET` `PATCH` `DELETE` | `/v1/conversations/{id}` | Messages; rename or change subject/mode; delete |
| `GET` | `/v1/conversations/{id}/export` | Markdown download |
| `GET` `POST` | `/v1/documents` | List with chunk counts; upload (multipart `files`) and re-index |
| `PATCH` | `/v1/documents/{name}` | `{"enabled": false}` leaves it out of search |
| `DELETE` | `/v1/documents/{name}` | Delete and re-index; 409 for notes from packs |
| `GET` | `/v1/documents/progress` | Indexing stage and counts |
| `GET` | `/v1/documents/{name}/file` | The original file, for citation links (`#page=N`) |
| `GET` | `/v1/packs` | Loaded curriculum packs with versions |
| `GET` | `/v1/skills` | Skills, optionally for one `subject` |
| `POST` | `/v1/quiz` | Questions for `skill_id`, or a mix of due and weak skills; never includes answers |
| `POST` | `/v1/quiz/write` | Questions on a `topic`, written and checked by the model |
| `POST` | `/v1/quiz/answer` | Grade one answer; returns feedback, the expected answer, explanation and new mastery |
| `GET` | `/v1/progress` | Per-skill mastery, status and next review; streak; suggestion |
| `DELETE` | `/v1/progress` | Reset all practice history |

## Frontend

`src/App.tsx` owns the chat state and switches between three screens: Chat,
Practice (`PracticeView`: setup, one question at a time with instant feedback,
summary) and Progress (`ProgressView`). It composes small components:
`Sidebar` (sections and conversations), `MessageBubble` (Markdown with KaTeX, mhchem and
highlight.js, citations, copy; Python code blocks become a `CodeBlock` that can be
edited and run), `Composer`, `LibraryPanel` and `ModelsPanel` (also the first-run setup). `src/api.ts` is
the only module that talks to the backend; `streamAsk` reads the SSE body with
`fetch` and a small incremental parser (`src/lib/sse.ts`) because `EventSource`
cannot send a POST body. Tests use Vitest and Testing Library against a mocked
`fetch`, including a full send-and-stream flow through `App`.

Images in answers load only from the backend itself; any other image is shown
as its description, so a document or model can't make the app contact a server.

Playwright tests in `e2e/` drive the real UI against the real backend with the
fake model. They cover the main flows, keyboard use and a 320-pixel-wide screen,
and run axe's WCAG 2.2 A and AA rules on every screen in both themes. Automated
rules catch only part of what WCAG asks for, so they don't replace trying the
app with a screen reader.
