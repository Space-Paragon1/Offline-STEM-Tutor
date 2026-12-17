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
satisfies the :class:`Tool` protocol below.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from importlib.metadata import entry_points
from typing import Protocol, runtime_checkable

from stem_tutor.core.types import Subject

log = logging.getLogger(__name__)

ENTRY_POINT_GROUP = "stem_tutor.tools"


@dataclass(frozen=True)
class ToolResult:
    answer: str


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

    def find(self, question: str, subject: Subject) -> Tool | None:
        for tool in self._tools.values():
            if subject in tool.subjects and tool.matches(question):
                return tool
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
    from stem_tutor.tools.chemistry import MolarityTool, MolarMassTool
    from stem_tutor.tools.cs import ComplexityTool

    # Molarity goes first: "molarity of 10 g NaCl (molar mass 58.44)" is a molarity question.
    registry = ToolRegistry([MolarityTool(), MolarMassTool(), ComplexityTool()])
    if load_plugins:
        registry.load_entry_points()
    return registry
