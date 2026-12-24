# Writing a tool plugin

A *tool* answers a kind of question exactly, without the language model: a
molar mass, a balanced equation, an algorithm's complexity. Tools are tried
before retrieval and generation, so their answers are instant and always
right. A plugin is an ordinary Python package that adds tools. Once it's
installed, its tools work everywhere the built-in ones do:

- **in chat**, when a student's question matches;
- **when the model picks a tool** for a question your `matches()` missed (works best with `args_model`
  fields with clear names, since that is all the model sees besides the description);
- **over HTTP**, at `POST /v1/tools/{name}/call` with typed arguments;
- **to other agents**, through the MCP server (`stem-tutor mcp`).

[`examples/plugin-half-life`](../examples/plugin-half-life) is a complete
plugin to copy. This page explains each part.

## The contract

```python
from pydantic import BaseModel, Field

from stem_tutor.core.types import Subject
from stem_tutor.tools import ToolResult


class DensityArgs(BaseModel):
    mass_g: float = Field(gt=0, description="Mass in grams.")
    volume_ml: float = Field(gt=0, description="Volume in millilitres.")


class DensityTool:
    name = "density"                      # lower_snake_case, unique
    description = "Computes density from mass and volume."
    subjects = frozenset({Subject.CHEM})  # where chat may use it
    args_model = DensityArgs              # typed calls (optional)

    def matches(self, question: str) -> bool:
        """Cheap check: should this tool answer the question?"""
        return "density" in question.lower()

    def run(self, question: str) -> ToolResult:
        """Answer a free-text question from chat."""
        ...  # find the numbers in the question, then:
        return self.invoke(DensityArgs(mass_g=..., volume_ml=...))

    def invoke(self, args: DensityArgs) -> ToolResult:
        """Answer from validated arguments."""
        d = args.mass_g / args.volume_ml
        return ToolResult(
            f"Density = **{d:.3g} g/mL**\n\n1. ρ = m / V = {args.mass_g:g} g / {args.volume_ml:g} mL",
            data={"density": d, "unit": "g/mL"},
        )
```

| Member | Required | Notes |
|---|---|---|
| `name` | yes | 2–48 characters: lower-case letters, digits, `_`. It is the MCP and function-calling name. |
| `description` | yes | One sentence on what it computes. Agents read it to decide when to call the tool. |
| `subjects` | yes | Any of `Subject.CS`, `Subject.CHEM`, `Subject.MATH` and `Subject.PHYSICS`. Chat only offers the tool in these subjects. |
| `matches(question)` | yes | Must be fast and must not raise. Return `True` only when you can answer. |
| `run(question)` | yes | Returns a `ToolResult`. Raise `ValueError` with a student-facing message if you can't answer. |
| `main_subject` | no | For a tool in several subjects: the one to suggest when a student asks in another subject. |
| `args_model` | no | A pydantic model. Its JSON Schema is published in `GET /v1/tools` and over MCP. |
| `invoke(args)` | with `args_model` | Receives an instance of `args_model`, already validated. |

A tool without `args_model` still works with typed callers: it gets a
`{"question": "..."}` schema and its `run()` is called.

`ToolResult.answer` is Markdown for people: lead with the result in bold, then
numbered steps, the way a tutor would show the working. `ToolResult.data` is
for programs: plain JSON values that callers (and MCP's `structuredContent`)
can use without parsing text.

## Registering it

Declare the class (or an instance) under the `stem_tutor.tools` entry point
group:

```toml
[project.entry-points."stem_tutor.tools"]
density = "my_plugin:DensityTool"
```

`pip install` your package and the tutor finds it on its next start. A plugin
that fails to import, or whose name is already taken, is logged and skipped;
it never stops the tutor from starting. Built-in tools win name clashes.

## Testing it

```python
from stem_tutor.tools.testing import assert_valid_tool

def test_contract():
    assert_valid_tool(DensityTool())
```

`assert_valid_tool` checks the name, description and subjects, that
`matches()` returns a bool for a range of questions without raising, and that
the argument schema is valid JSON Schema. From the command line:

```bash
stem-tutor tools --check                                  # every installed tool
stem-tutor tools --call density --args '{"mass_g": 10, "volume_ml": 4}'
```

## Guidelines

- **Be exact or say no.** A tool's answer is shown as *Exact tool*. If the
  question is ambiguous or the input is outside what you handle, return a
  message that says what you need, rather than guess.
- **Show the working.** Students learn from the steps, and they're how a
  wrong input gets noticed.
- **Keep `matches()` narrow.** The first matching tool wins, and a greedy
  matcher steals questions from the model and from other tools.
- **Stay offline and quick.** No network calls; aim for well under 100 ms.
