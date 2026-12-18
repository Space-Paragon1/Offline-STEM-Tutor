"""Checks a tool against the plugin contract. Use it in a plugin's own tests::

    from stem_tutor.tools.testing import assert_valid_tool

    def test_contract():
        assert_valid_tool(MyTool())

``stem-tutor tools --check`` runs the same checks on every installed tool.
"""

from __future__ import annotations

import json

from pydantic import BaseModel

from stem_tutor.core.types import Subject
from stem_tutor.tools.base import TOOL_NAME_RE, StructuredTool, Tool, input_schema

SAMPLE_QUESTIONS = ("", "hello", "What is 2 + 2?", "explain recursion", "molar mass of H2O")


def check_tool(tool: object) -> list[str]:
    """Everything wrong with ``tool``, as readable sentences. Empty means it's valid."""
    if not isinstance(tool, Tool):
        return [
            f"{tool!r} isn't a tool: it needs name, description, subjects, matches() and run()."
        ]
    problems: list[str] = []
    name = getattr(tool, "name", "")
    if not isinstance(name, str) or not TOOL_NAME_RE.match(name):
        problems.append(
            f"name {name!r} must be 2-48 characters of lower-case letters, digits and "
            "underscores, starting with a letter (it is used as an MCP and function name)."
        )
    if not isinstance(tool.description, str) or not tool.description.strip():
        problems.append("description must be a non-empty string.")
    elif len(tool.description) > 1024:
        problems.append("description should be under 1024 characters.")
    subjects = tool.subjects
    if not isinstance(subjects, (set, frozenset)) or not subjects:
        problems.append("subjects must be a non-empty set of Subject values.")
    elif not all(isinstance(s, Subject) for s in subjects):
        problems.append(f"subjects must contain Subject values, got {sorted(map(str, subjects))}.")
    for q in SAMPLE_QUESTIONS:
        try:
            answer = tool.matches(q)
        except Exception as e:
            problems.append(f"matches({q!r}) raised {type(e).__name__}: {e}")
            break
        if not isinstance(answer, bool):
            problems.append(f"matches({q!r}) must return a bool, not {type(answer).__name__}.")
            break
    if isinstance(tool, StructuredTool):
        model = tool.args_model
        if not (isinstance(model, type) and issubclass(model, BaseModel)):
            problems.append("args_model must be a pydantic BaseModel subclass.")
            return problems
    try:
        schema = input_schema(tool)
        json.dumps(schema)
    except Exception as e:
        problems.append(f"the argument schema can't be generated as JSON: {e}")
    else:
        if schema.get("type") != "object":
            problems.append("the argument schema must describe an object.")
    return problems


def assert_valid_tool(tool: object) -> None:
    """Raise ``AssertionError`` listing every problem :func:`check_tool` finds."""
    problems = check_tool(tool)
    if problems:
        raise AssertionError("Invalid tool:\n- " + "\n- ".join(problems))
