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
`name`, `description`, `subjects`, a `matches(question)` method and a
`run(question)` method that returns a `ToolResult`:

```python
from stem_tutor.core.types import Subject
from stem_tutor.tools import ToolResult


class IdealGasTool:
    name = "ideal_gas"
    description = "Solves PV = nRT for the missing quantity."
    subjects = frozenset({Subject.CHEM})

    def matches(self, question: str) -> bool:
        return "ideal gas" in question.lower()

    def run(self, question: str) -> ToolResult:
        ...
        return ToolResult(answer="...")
```

To ship it inside this repo, add it to `default_registry()` in
`stem_tutor/tools/base.py`. To ship it as a separate package, declare an entry
point and it is picked up automatically:

```toml
[project.entry-points."stem_tutor.tools"]
ideal_gas = "my_package.gas:IdealGasTool"
```

Show your working in the answer. Students learn from the steps, not just the number.

## Adding an LLM provider

Implement the `LLMProvider` protocol in `stem_tutor/llm/base.py` (`name`,
`is_ready`, `error`, `load()`, `generate()`), then add a branch to
`create_provider()` in `stem_tutor/llm/__init__.py` and a value to
`Settings.llm_provider`.

## Roadmap

See [docs/ROADMAP.md](docs/ROADMAP.md). Issues labelled `good first issue` are a
good place to start.
