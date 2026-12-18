"""Deterministic Computer Science tools."""

from __future__ import annotations

import re
from dataclasses import dataclass

from pydantic import BaseModel, Field

from stem_tutor.core.types import Subject
from stem_tutor.tools.base import ToolResult


@dataclass(frozen=True)
class Complexity:
    name: str
    best: str
    average: str
    worst: str
    space: str
    note: str


# Patterns are matched against the lower-cased question, most specific first.
# fmt: off
_ALGORITHMS: list[tuple[re.Pattern[str], Complexity]] = [
    (re.compile(r"\bbinary search tree|\bbst\b"), Complexity(
        "Binary search tree (search/insert)", "O(1)", "O(log n)", "O(n)", "O(n)",
        "Worst case happens when the tree degenerates into a list; "
        "self-balancing trees (AVL, red-black) guarantee O(log n).")),
    (re.compile(r"\bbinary search\b"), Complexity(
        "Binary search", "O(1)", "O(log n)", "O(log n)", "O(1) iterative, O(log n) recursive",
        "Requires a sorted array; each step halves the search range.")),
    (re.compile(r"\blinear search\b"), Complexity(
        "Linear search", "O(1)", "O(n)", "O(n)", "O(1)",
        "Checks elements one by one; works on unsorted data.")),
    (re.compile(r"\bbubble sort\b"), Complexity(
        "Bubble sort", "O(n)", "O(n²)", "O(n²)", "O(1)",
        "Best case O(n) needs the early-exit check when no swaps happen.")),
    (re.compile(r"\binsertion sort\b"), Complexity(
        "Insertion sort", "O(n)", "O(n²)", "O(n²)", "O(1)",
        "Fast on small or nearly sorted inputs; stable.")),
    (re.compile(r"\bselection sort\b"), Complexity(
        "Selection sort", "O(n²)", "O(n²)", "O(n²)", "O(1)",
        "Always scans the rest of the array; makes at most n swaps.")),
    (re.compile(r"\bmerge ?sort\b"), Complexity(
        "Merge sort", "O(n log n)", "O(n log n)", "O(n log n)", "O(n)",
        "Stable; the O(n) extra space is for merging.")),
    (re.compile(r"\bquick ?sort\b"), Complexity(
        "Quicksort", "O(n log n)", "O(n log n)", "O(n²)", "O(log n)",
        "Worst case comes from bad pivots; random pivots make it very unlikely.")),
    (re.compile(r"\bheap ?sort\b"), Complexity(
        "Heapsort", "O(n log n)", "O(n log n)", "O(n log n)", "O(1)",
        "In place but not stable.")),
    (re.compile(r"\bcounting sort\b"), Complexity(
        "Counting sort", "O(n + k)", "O(n + k)", "O(n + k)", "O(k)",
        "k is the range of key values; not a comparison sort.")),
    (re.compile(r"\bradix sort\b"), Complexity(
        "Radix sort", "O(d·(n + b))", "O(d·(n + b))", "O(d·(n + b))", "O(n + b)",
        "d digits in base b; not a comparison sort.")),
    (re.compile(r"\bbreadth[- ]first|\bbfs\b"), Complexity(
        "Breadth-first search", "O(V + E)", "O(V + E)", "O(V + E)", "O(V)",
        "With an adjacency list; finds shortest paths in unweighted graphs.")),
    (re.compile(r"\bdepth[- ]first|\bdfs\b"), Complexity(
        "Depth-first search", "O(V + E)", "O(V + E)", "O(V + E)", "O(V)",
        "With an adjacency list; space is the recursion stack or explicit stack.")),
    (re.compile(r"\bdijkstra"), Complexity(
        "Dijkstra's algorithm (binary heap)", "O((V + E) log V)", "O((V + E) log V)",
        "O((V + E) log V)", "O(V)",
        "Needs non-negative edge weights; a Fibonacci heap gives O(E + V log V).")),
    (re.compile(r"\bhash ?(table|map)|\bdictionary lookup"), Complexity(
        "Hash table (lookup/insert/delete)", "O(1)", "O(1)", "O(n)", "O(n)",
        "Worst case when many keys collide; a good hash function keeps it rare.")),
]
# fmt: on

# The whole table, for question generators and docs.
ALGORITHMS: tuple[Complexity, ...] = tuple(info for _, info in _ALGORITHMS)

_TRIGGER_RE = re.compile(
    r"complexit|big[- ]?o\b|\bruntime\b|running time|time cost|how fast|space cost"
)


def lookup(question: str) -> Complexity | None:
    q = question.lower()
    for pattern, info in _ALGORITHMS:
        if pattern.search(q):
            return info
    return None


class ComplexityArgs(BaseModel):
    algorithm: str = Field(
        min_length=2, max_length=200, description="An algorithm or data structure, e.g. heapsort."
    )


class ComplexityTool:
    name = "complexity"
    description = "Looks up the time and space complexity of common algorithms."
    subjects = frozenset({Subject.CS})
    args_model = ComplexityArgs

    def matches(self, question: str) -> bool:
        return bool(_TRIGGER_RE.search(question.lower())) and lookup(question) is not None

    def run(self, question: str) -> ToolResult:
        info = lookup(question)
        if info is None:  # pragma: no cover - guarded by matches()
            raise ValueError("No known algorithm in the question.")
        return self._answer(info)

    def invoke(self, args: ComplexityArgs) -> ToolResult:
        info = lookup(args.algorithm)
        if info is None:
            known = ", ".join(c.name for c in ALGORITHMS)
            raise ValueError(f"I don't have **{args.algorithm}** in my table. I know: {known}.")
        return self._answer(info)

    @staticmethod
    def _answer(info: Complexity) -> ToolResult:
        return ToolResult(
            f"**{info.name}**\n\n"
            "| Case | Time |\n|---|---|\n"
            f"| Best | {info.best} |\n| Average | {info.average} |\n| Worst | {info.worst} |\n\n"
            f"**Space:** {info.space}\n\n{info.note}",
            data={
                "algorithm": info.name,
                "best": info.best,
                "average": info.average,
                "worst": info.worst,
                "space": info.space,
            },
        )
