# Contributing

Thanks for helping build an offline tutor that anyone can run. This guide gets
you from clone to a passing pull request.

## Setup

You need Python 3.10+ and Node.js 22+.

```bash
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
make install          # backend with dev tools + frontend deps
pre-commit install    # optional: lint on every commit
```

You do **not** need a GGUF model to develop. Run the backend with the fake
provider:

```bash
make serve-fake       # backend on http://127.0.0.1:8123
make frontend         # UI on http://localhost:1420
```

To use a real model, install the extras with `make install-full` and put a GGUF
file at `backend/models/model.gguf`.

## Before you open a pull request

```bash
make check            # lint, format check, mypy, tests, frontend build
```

CI runs the same steps on Python 3.10 and 3.12.

- **Tests.** New behaviour needs a test. Tests live in `backend/tests/` and must
  not download models or need network access; use the `fake_llm` fixture and
  `HashEncoder` from `conftest.py`.
- **Types.** The backend is checked with `mypy --strict`.
- **Style.** `ruff` handles linting and formatting. Run `make format`.
- **Commits.** Use [Conventional Commits](https://www.conventionalcommits.org/):
  `feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`.

## Adding a tool

Tools answer questions exactly, without the LLM. A tool is any class with a
`name`, `description`, `subjects`, `matches(question)` and `run(question)`;
add an `args_model` and `invoke(args)` so it can also be called with typed
arguments over HTTP and MCP. [docs/PLUGINS.md](docs/PLUGINS.md) explains the
contract, and [examples/plugin-half-life](examples/plugin-half-life) is a
complete plugin to copy.

To ship a tool inside this repo, add it to `default_registry()` in
`stem_tutor/tools/base.py` (order matters: the first matching tool wins). To
ship it as its own package, declare a `stem_tutor.tools` entry point. Either
way, `stem-tutor tools --check` must pass, and answers should show their
working: students learn from the steps, not just the number.

## Adding an LLM provider

Implement the `LLMProvider` protocol in `stem_tutor/llm/base.py` (`name`,
`is_ready`, `error`, `load()`, `generate()`), then add a branch to
`create_provider()` in `stem_tutor/llm/__init__.py` and a value to
`Settings.llm_provider`.

## Writing a curriculum pack

A pack is a JSON file of skills and questions. Put it in `backend/data/packs/`
(or contribute it to `backend/stem_tutor/learning/packs/`) and check it with
`stem-tutor packs --validate my-pack.json`.

```json
{
  "id": "ap-chemistry",
  "name": "AP Chemistry",
  "version": "1.0.0",
  "skills": [{"id": "gas-laws", "name": "Gas laws", "subject": "chem"}],
  "questions": [
    {
      "kind": "numeric", "id": "ap-gas-1", "skill": "gas-laws",
      "prompt": "2.0 mol of gas at 300 K occupies 10 L. What is its pressure in atm? (R = 0.0821)",
      "answer": 4.93, "unit": "", "tolerance": 0.02,
      "explanation": "P = nRT / V = 2.0 × 0.0821 × 300 / 10 = 4.93 atm."
    }
  ]
}
```

Question kinds:

- `multiple_choice`: `options` (2–6) and `answer`, the index of the right one.
- `numeric`: `answer`, an optional `unit` (`g/mol`, `mol/L`, `mol`, `g` or `L`
  accept equivalent units such as `M` and `mM`), a relative `tolerance` and an
  optional `abs_tolerance`.
- `short_answer`: a `rubric` of key ideas, each with `any_of` phrases (matched at
  the start of words, so `"stabili"` matches *stabilised* and *stability*) and
  the `feedback` to show when it's missing; plus `pass_score` and a
  `sample_answer`.

A pack can also carry `documents`: short notes that join the library, are searched for the
pack's subjects and can be cited in answers. Students can switch them off but not edit them.

```json
"documents": [{"name": "gas-laws.md", "text": "# Gas laws\n\nPV = nRT ..."}]
```

Names must be plain `.md` or `.txt` file names, unique within the pack.

The test suite checks that every built-in question's own answer grades as
correct, so a typo in an answer key fails CI.

## Roadmap

See [docs/ROADMAP.md](docs/ROADMAP.md). Issues labelled `good first issue` are a
good place to start.
