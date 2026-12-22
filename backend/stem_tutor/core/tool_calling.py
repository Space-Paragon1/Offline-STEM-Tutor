"""Letting the model choose a tool.

Keyword rules are instant but only know the phrasings we thought of. A model
can read "how heavy is a mole of table salt?" and call
``molar_mass(formula="NaCl")``. The model only fills in a form; the tool still
computes the answer, so the arithmetic is as reliable as before.

Small local models make mistakes, so nothing they say is taken on trust:

1. The output is constrained to JSON for one of the listed tools (a grammar in
   llama.cpp, ``format`` in Ollama), so it always parses.
2. The arguments are validated against the tool's schema. One retry with the
   error message is allowed.
3. **Grounding:** every quantity in the arguments must appear in the question or
   the recent conversation. A model that makes up "500 mL" is ignored, and the
   question goes to the normal answer path.
4. The answer starts by saying how the question was read, so the student can
   spot a misunderstanding.

The prompt contains the question and recent messages but no retrieved
documents, so text inside an uploaded file can't trigger a tool.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from stem_tutor.core.prompts import neutralise
from stem_tutor.core.types import Message, Role, Subject
from stem_tutor.llm.base import GenerationParams, LLMProvider, LLMUnavailableError
from stem_tutor.tools.base import (
    Tool,
    ToolError,
    ToolInputError,
    ToolRegistry,
    ToolResult,
    UnknownToolError,
    input_schema,
)
from stem_tutor.tools.mathematics.text import normalize
from stem_tutor.tools.numbers import NUMBER, to_float

log = logging.getLogger(__name__)

NO_TOOL = "none"
MAX_TOKENS = 200
MAX_QUESTION_CHARS = 600  # keeps the prompt inside a 2048-token context window
HISTORY_MESSAGES = 4
HISTORY_CHARS = 300


@dataclass(frozen=True)
class ToolChoice:
    """A successful call the model asked for."""

    tool: str
    arguments: dict[str, Any]
    result: ToolResult


# ---------------------------------------------------------------------------
# Describing the tools to the model
# ---------------------------------------------------------------------------

_KEPT = ("type", "enum", "const")


def compact_schema(schema: Mapping[str, Any]) -> dict[str, Any]:
    """The parts of a JSON Schema that decide its shape, with ``$ref`` filled in.

    Limits such as ``maxLength`` are left to validation afterwards: as grammar
    rules they are slow, and not every backend supports them.
    """
    defs = schema.get("$defs", {})

    def walk(node: Mapping[str, Any], depth: int) -> dict[str, Any]:
        if depth > 12:  # a self-referencing model; accept any value from here on
            return {}
        if "$ref" in node:
            return walk(defs[str(node["$ref"]).rsplit("/", 1)[-1]], depth + 1)
        out: dict[str, Any] = {k: node[k] for k in _KEPT if k in node}
        if "properties" in node:
            out["properties"] = {k: walk(v, depth + 1) for k, v in node["properties"].items()}
            out["required"] = list(node.get("required", []))
            out["additionalProperties"] = False
        if isinstance(node.get("items"), Mapping):
            out["items"] = walk(node["items"], depth + 1)
        for key in ("anyOf", "oneOf"):
            if key in node:
                out["anyOf"] = [walk(v, depth + 1) for v in node[key]]
        return out

    return walk(schema, 0)


def choice_schema(tools: Iterable[Tool]) -> dict[str, Any]:
    """Either ``{"tool": "none"}`` or one tool's name with its arguments."""
    options: list[dict[str, Any]] = [
        {
            "type": "object",
            "properties": {"tool": {"const": NO_TOOL}},
            "required": ["tool"],
            "additionalProperties": False,
        }
    ]
    for tool in tools:
        options.append(
            {
                "type": "object",
                "properties": {
                    "tool": {"const": tool.name},
                    "arguments": compact_schema(input_schema(tool)),
                },
                "required": ["tool", "arguments"],
                "additionalProperties": False,
            }
        )
    return {"anyOf": options}


def _signature(tool: Tool) -> str:
    """``molar_mass(formula: string)`` — far fewer tokens than the JSON Schema."""
    schema = compact_schema(input_schema(tool))

    def kind(node: Mapping[str, Any]) -> str:
        if "enum" in node:
            return "|".join(map(str, node["enum"]))
        if "anyOf" in node:
            return "|".join(kind(n) for n in node["anyOf"] if n.get("type") != "null")
        if node.get("type") == "array":
            return f"[{kind(node.get('items', {}))}]"
        if "properties" in node:
            return "{" + ", ".join(f"{k}: {kind(v)}" for k, v in node["properties"].items()) + "}"
        return str(node.get("type", "any"))

    required = set(schema.get("required", []))
    fields = ", ".join(
        f"{name}{'' if name in required else '?'}: {kind(node)}"
        for name, node in schema.get("properties", {}).items()
    )
    return f"{tool.name}({fields})"


def build_tool_prompt(
    question: str, tools: Sequence[Tool], history: Sequence[Message] = (), problem: str = ""
) -> str:
    listed = "\n".join(f"- {_signature(t)}: {t.description}" for t in tools)
    sections = [
        "<SYSTEM>\nYou choose a calculator for a student's question. Reply with JSON only.\n"
        "Rules:\n"
        "- If the question asks for an explanation or no tool fits, reply "
        f'{{"tool": "{NO_TOOL}"}}.\n'
        '- Otherwise reply {"tool": NAME, "arguments": {...}}.\n'
        "- Copy numbers and units exactly as given. Never convert, calculate or guess a number.\n"
        "- If a needed number is missing, use no tool.\n"
        "- Write substances as formulas (water is H2O). Leave out arguments you don't need.\n"
        "</SYSTEM>",
        f"<TOOLS>\n{listed}\n</TOOLS>",
    ]
    recent = list(history)[-HISTORY_MESSAGES:]
    if recent:
        turns = "\n".join(
            f"{'Student' if m.role is Role.USER else 'Tutor'}: "
            f"{neutralise(m.content.strip()[:HISTORY_CHARS])}"
            for m in recent
        )
        sections.append(f"<CONVERSATION_HISTORY>\n{turns}\n</CONVERSATION_HISTORY>")
    sections.append(f"<USER_QUESTION>\n{neutralise(question.strip())}\n</USER_QUESTION>")
    if problem:
        sections.append(f"<PROBLEM>\nYour last reply was rejected: {problem}\n</PROBLEM>")
    return "\n\n".join(sections) + "\n\nJSON:"


# ---------------------------------------------------------------------------
# Grounding
# ---------------------------------------------------------------------------

_NUMBER_RE = re.compile(NUMBER)
_COUNTING = (
    *("zero", "one", "two", "three", "four", "five", "six"),
    *("seven", "eight", "nine", "ten", "eleven", "twelve"),
)
_WORD_NUMBERS: dict[str, tuple[float, ...]] = {
    word: (float(i),) for i, word in enumerate(_COUNTING)
} | {
    "half": (0.5, 2.0),
    "third": (3.0, 1 / 3),
    "quarter": (0.25, 4.0),
    "twice": (2.0,),
    "double": (2.0,),
    "squared": (2.0,),
    "square": (2.0,),
    "cubed": (3.0,),
    "cube": (3.0,),
    "second": (2.0,),
    "fourth": (4.0,),
    "hundred": (100.0,),
    "thousand": (1000.0,),
    "stp": (0.0, 1.0, 273.15, 101.325),
}
# Digits that aren't amounts: subscripts and charges in H2O, Ca(OH)2 and Fe^3+, and the
# "= 0" a model adds when asked for the roots of an expression.
_NOT_AMOUNTS_RE = re.compile(
    r"\^\s*\d*\s*[+-](?=\s|$|\))|(?<=[A-Z])\d+|(?<=[A-Z][a-z])\d+|(?<=[)\]])\d+|=\s*0\s*(?=$|;)"
)


def _magnitudes(text: str) -> set[float]:
    values: set[float] = set()
    for match in _NUMBER_RE.finditer(text):
        try:
            values.add(abs(to_float(match.group(1))))
        except (ValueError, OverflowError):
            continue
    # Also each plain run of digits, so "x^2-3" and "1.8 x 10^-5" both give their parts.
    values |= {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)}
    return values


def _known_values(context: str) -> set[float]:
    values = _magnitudes(normalize(context))
    for word in re.findall(r"[a-z]+", context.lower()):
        values.update(_WORD_NUMBERS.get(word, ()))
    return values


def ungrounded(arguments: Any, context: str) -> list[str]:
    """Quantities in the arguments that don't appear in ``context``.

    Signs are ignored because questions state them in words ("below zero").
    """
    known = _known_values(context)

    def missing(value: float) -> bool:
        return not any(abs(abs(value) - k) <= 1e-9 * max(1.0, k) for k in known)

    found: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, bool) or node is None:
            return
        if isinstance(node, (int, float)):
            if missing(float(node)):
                found.append(f"{node:g}")
        elif isinstance(node, str):
            text = _NOT_AMOUNTS_RE.sub(" ", normalize(node))
            found.extend(n for n in re.findall(r"\d+(?:\.\d+)?", text) if missing(float(n)))
        elif isinstance(node, Mapping):
            for v in node.values():
                walk(v)
        elif isinstance(node, (list, tuple)):
            for v in node:
                walk(v)

    walk(arguments)
    return found


# ---------------------------------------------------------------------------
# Choosing
# ---------------------------------------------------------------------------

_CONCRETE_RE = re.compile(r"\d|[=^²³√∫π→]|->|\b[A-Z][a-z]?(?:[A-Z][a-z]?)+\b")
_AMOUNT_WORDS_RE = re.compile(
    r"\bhow\s+(?:much|many|heavy|big|fast|slow|long|acidic|basic)\b"
    r"|\b(?:calculate|compute|work\s+out|solve|balance|simplify|factor|expand|evaluate)\b",
    re.I,
)


_CONCEPT_RE = re.compile(
    r"^\W*(?:why|when|explain|define|describe|how (?:does|do|is|are))\b"
    r"|\b(?:means?|meaning|definition|measures?|difference|used for)\b"
    r"|^\W*what(?:'s| is| are)(?: (?!of\b|for\b)[\w-]+){1,4}\W*$",
    re.IGNORECASE,
)


def asks_for_explanation(question: str) -> bool:
    """ "What does molar mass mean?" rather than "What is the molar mass of salt?".

    Both mention a tool's subject, but only the second is missing a value the student
    could give. Anything with a number in it is treated as a calculation.
    """
    return _CONCEPT_RE.search(question) is not None and not re.search(r"\d", question)


def looks_computable(question: str) -> bool:
    """Is it worth asking the model for a tool?

    Choosing takes a model call, which is seconds on a slow CPU. "Explain
    recursion" has nothing a calculator could use, so it skips the call.
    """
    if "```" in question:  # code to explain or debug
        return False
    return bool(_CONCRETE_RE.search(question) or _AMOUNT_WORDS_RE.search(question))


def _parse_reply(reply: str) -> dict[str, Any] | None:
    start = reply.find("{")
    if start < 0:
        return None
    try:
        value, _ = json.JSONDecoder().raw_decode(reply[start:])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


class ToolCaller:
    """Asks the model for a tool call, checks it, and runs it."""

    def __init__(self, llm: LLMProvider, registry: ToolRegistry) -> None:
        self.llm = llm
        self.registry = registry

    def choose(
        self, question: str, subject: Subject, history: Sequence[Message] = ()
    ) -> ToolChoice | None:
        """The answered tool call, or None when the question should be answered normally."""
        tools = [t for t in self.registry if subject in t.subjects]
        if not tools or len(question) > MAX_QUESTION_CHARS:
            return None
        params = GenerationParams(
            max_tokens=MAX_TOKENS, temperature=0.0, top_p=1.0, json_schema=choice_schema(tools)
        )
        recent = list(history)[-HISTORY_MESSAGES:]
        context = "\n".join([*(m.content for m in recent), question])
        offered = {t.name for t in tools}
        problem = ""
        for _ in range(2):
            prompt = build_tool_prompt(question, tools, recent, problem)
            try:
                reply = _parse_reply(self.llm.generate(prompt, params))
            except LLMUnavailableError as e:
                log.warning("Tool choice failed: %s", e)
                return None
            if reply is None or reply.get("tool") not in offered:
                return None
            name = str(reply["tool"])
            raw = reply.get("arguments")
            # Models often write null for "not given"; that's the same as leaving it out.
            args = {k: v for k, v in raw.items() if v is not None} if isinstance(raw, dict) else {}
            made_up = ungrounded(self._without_defaults(name, args), context)
            if made_up:
                log.info("Rejected %s: %s not in the question", name, ", ".join(made_up))
                return None
            try:
                return ToolChoice(name, args, self.registry.call(name, args))
            except ToolInputError as e:
                problem = str(e)
                log.info("Retrying %s: %s", name, problem)
            except (ToolError, UnknownToolError) as e:
                log.info("%s couldn't answer: %s", name, e)
                return None
        return None

    def _without_defaults(self, name: str, args: Mapping[str, Any]) -> dict[str, Any]:
        """Spelling out a default (``order: 1``) isn't making a number up."""
        tool = self.registry.get(name)
        properties = input_schema(tool).get("properties", {}) if tool else {}
        return {k: v for k, v in args.items() if properties.get(k, {}).get("default") != v}


def describe_choice(choice: ToolChoice) -> str:
    """One line saying how the question was read."""

    def show(value: Any) -> str:
        if isinstance(value, dict):
            return " ".join(show(v) for v in value.values())
        if isinstance(value, list):
            return ", ".join(show(v) for v in value)
        return str(value)

    parts = ", ".join(
        f"{k.replace('_', ' ')} `{show(v).replace('`', '')}`" for k, v in choice.arguments.items()
    )
    label = choice.tool.replace("_", " ")
    return f"*I read this as **{label}** with {parts}.*" if parts else f"*I used **{label}**.*"
