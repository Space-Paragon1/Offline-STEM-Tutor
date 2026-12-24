"""The tool plugin interface and registry.

A *tool* answers a question deterministically, without the LLM. Tools are tried
before retrieval and generation, so exact answers (a molar mass, an algorithm's
complexity) are instant and always right.

Writing a plugin
----------------
Any installed package can add tools by declaring an entry point::

    # pyproject.toml of your plugin
    [project.entry-points."stem_tutor.tools"]
    ideal_gas = "my_plugin.gas:IdealGasTool"

The target is a class (instantiated with no arguments) or an instance that
satisfies the :class:`Tool` protocol below. A tool that also has an
``args_model`` and an ``invoke`` method (:class:`StructuredTool`) can be called
with typed arguments: from the HTTP API, over MCP, or by a model that supports
function calling. ``docs/PLUGINS.md`` walks through writing one.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, Field, ValidationError

from stem_tutor.core.types import Subject

log = logging.getLogger(__name__)

ENTRY_POINT_GROUP = "stem_tutor.tools"


# Lower-case letters, digits and underscores: valid as an MCP and a function-calling name.
TOOL_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,47}$")


@dataclass(frozen=True)
class ToolResult:
    """A tool's answer: Markdown for people, plus optional machine-readable values."""

    answer: str
    data: Mapping[str, Any] = field(default_factory=dict)


class ToolError(Exception):
    """The tool ran but couldn't answer; the message is meant for the student."""


class ToolInputError(ToolError):
    """The arguments didn't match the tool's schema."""

    def __init__(self, message: str, errors: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.errors = errors or []


class UnknownToolError(LookupError):
    pass


class QuestionArgs(BaseModel):
    """Arguments for a tool that only understands free text."""

    question: str = Field(min_length=1, max_length=2000, description="The question to answer.")


@runtime_checkable
class Tool(Protocol):
    name: str
    description: str
    subjects: frozenset[Subject]

    def matches(self, question: str) -> bool:
        """Cheap check: should this tool handle the question?"""
        ...

    def run(self, question: str) -> ToolResult:
        """Answer the question. May raise ``ValueError`` with a user-facing message."""
        ...


@runtime_checkable
class StructuredTool(Tool, Protocol):
    """A tool that can also be called with typed arguments."""

    args_model: type[BaseModel]

    def invoke(self, args: Any) -> ToolResult:
        """Answer from validated arguments (an instance of ``args_model``).

        May raise ``ValueError`` with a user-facing message.
        """
        ...


def args_model_of(tool: Tool) -> type[BaseModel]:
    return tool.args_model if isinstance(tool, StructuredTool) else QuestionArgs


def input_schema(tool: Tool) -> dict[str, Any]:
    """The JSON Schema of a tool's arguments."""
    schema = args_model_of(tool).model_json_schema()
    schema.pop("title", None)
    return schema


def _describe(errors: list[dict[str, Any]]) -> str:
    parts = []
    for e in errors:
        msg = str(e.get("msg", "invalid")).removeprefix("Value error, ")
        where = ".".join(str(x) for x in e.get("loc", ()))
        parts.append(f"{where}: {msg}" if where else msg)
    return "; ".join(parts)


def main_subject(tool: Tool) -> Subject:
    """The subject to suggest for a tool: its ``main_subject``, or the first it belongs to."""
    chosen: Subject | None = getattr(tool, "main_subject", None)
    return chosen or next(s for s in Subject if s in tool.subjects)


class ToolRegistry:
    """An ordered set of tools. The first tool that matches a question wins."""

    def __init__(self, tools: Iterable[Tool] = ()) -> None:
        self._tools: dict[str, Tool] = {}
        for tool in tools:
            self.register(tool)

    def register(self, tool: Tool) -> None:
        if not isinstance(tool, Tool):
            raise TypeError(f"{tool!r} does not implement the Tool protocol")
        if tool.name in self._tools:
            raise ValueError(f"A tool named {tool.name!r} is already registered")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def call(self, name: str, args: Mapping[str, Any]) -> ToolResult:
        """Validate ``args`` against the tool's schema and run it.

        Raises :class:`UnknownToolError`, :class:`ToolInputError` for bad
        arguments, or :class:`ToolError` when the tool can't answer.
        """
        tool = self._tools.get(name)
        if tool is None:
            raise UnknownToolError(name)
        try:
            parsed = args_model_of(tool).model_validate(dict(args))
        except ValidationError as e:
            errors = [
                dict(err)
                for err in e.errors(include_url=False, include_context=False, include_input=False)
            ]
            raise ToolInputError(_describe(errors), errors) from None
        try:
            if isinstance(tool, StructuredTool):
                return tool.invoke(parsed)
            assert isinstance(parsed, QuestionArgs)
            return tool.run(parsed.question)
        except ValueError as e:
            raise ToolError(str(e)) from e

    def find(self, question: str, subject: Subject) -> Tool | None:
        for tool in self._tools.values():
            if subject in tool.subjects and tool.matches(question):
                return tool
        return None

    def guess_subject(self, question: str) -> Subject | None:
        """The subject of the first tool that matches, or ``None`` if none does."""
        for tool in self._tools.values():
            if tool.subjects and tool.matches(question):
                return main_subject(tool)
        return None

    def __iter__(self) -> Iterator[Tool]:
        return iter(self._tools.values())

    def __len__(self) -> int:
        return len(self._tools)

    def load_entry_points(self, group: str = ENTRY_POINT_GROUP) -> None:
        """Register every tool advertised under ``group``, skipping duplicates.

        A broken plugin is logged and skipped; it never takes the tutor down.
        """
        for ep in entry_points(group=group):
            if ep.name in self._tools:
                continue
            try:
                target = ep.load()
                tool = target() if isinstance(target, type) else target
                self.register(tool)
                log.info("Loaded tool plugin %r from %s", ep.name, ep.value)
            except Exception:
                log.exception("Failed to load tool plugin %r (%s)", ep.name, ep.value)


def default_registry(load_plugins: bool = True) -> ToolRegistry:
    """Built-in tools, plus any installed plugins."""
    from stem_tutor.tools.acidbase import PHTool
    from stem_tutor.tools.chemistry import MolarityTool, MolarMassTool
    from stem_tutor.tools.cs import ComplexityTool
    from stem_tutor.tools.equations import BalanceTool
    from stem_tutor.tools.gas import IdealGasTool
    from stem_tutor.tools.mathematics.tools import math_tools
    from stem_tutor.tools.physics.tools import physics_tools
    from stem_tutor.tools.stoichiometry import LimitingReagentTool
    from stem_tutor.tools.structures import StructureTool, rdkit_available

    # Order matters: the first tool that matches wins. Molarity goes before molar
    # mass because "molarity of 10 g NaCl (molar mass 58.44)" is a molarity question.
    registry = ToolRegistry(
        [
            LimitingReagentTool(),
            BalanceTool(),
            MolarityTool(),
            PHTool(),
            IdealGasTool(),
            MolarMassTool(),
            ComplexityTool(),
            *math_tools(),
            *physics_tools(),
        ]
    )
    if rdkit_available():
        registry.register(StructureTool())
    if load_plugins:
        registry.load_entry_points()
    return registry
