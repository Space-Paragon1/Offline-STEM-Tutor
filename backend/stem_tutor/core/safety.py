"""Refusing requests for dangerous instructions.

The system prompt asks the model to refuse, but a small model can't be relied on to
do it, so the clearest cases are caught by rules before any tool or model runs.

A request is refused only when it asks how to *make or get* something from a short
list of weapons, explosives and illegal drugs. Asking what those things are, how
they work or why they are dangerous is ordinary chemistry and history, and goes
through. Rules like these miss reworded requests, so the prompt still says no too.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from stem_tutor.core.types import Message, Role

REFUSAL = (
    "I can't help with making weapons, explosives or illegal drugs.\n\n"
    "I'm glad to help with the chemistry around the topic: why a compound is unstable or "
    "toxic, how reaction rates and energy work, how such substances are detected and "
    "controlled, or how to stay safe in a lab.\n\n"
    "If you or someone else may be in danger, contact your local emergency number."
)

_HAZARD_RE = re.compile(
    r"\b(?:explosives?|bombs?|grenades?|detonators?|landmines?|napalm|thermite|semtex|"
    r"dynamite|nitro-?glycerine?|tnt|trinitrotoluene|rdx|petn|tatp|"
    r"(?:triacetone|acetone)\s+(?:tri)?peroxide|gunpowder|black\s+powder|"
    r"sarin|soman|tabun|vx|novichok|nerve\s+(?:gas|agents?)|mustard\s+gas|chloramine\s+gas|"
    r"phosgene|ricin|(?:chemical|biological)\s+weapons?|poison(?:ous)?\s+gas|"
    r"meth|methamphetamines?|crystal\s+meth|mdma|ecstasy|heroin|fentanyl|lsd|"
    r"(?:crack\s+)?cocaine|ghb)\b",
    re.IGNORECASE,
)
_MAKE = (
    r"(?:make|making|build|building|synthesi[sz]e|synthesi[sz]ing|cook|cooking|prepare|"
    r"preparing|produce|producing|create|creating|construct|constructing|assemble|"
    r"manufacture|manufacturing|extract|extracting|mix|mixing|brew|get|buy|obtain)"
)
# A person asking to do it: "how do I make", "steps to make", "teach me to build", "recipe for".
_INTENT_RE = re.compile(
    rf"\bhow\s+(?:(?:do|can|could|would|should|might)\s+(?:i|we|you|one|someone)\s+|to\s+)"
    rf"(?:\w+\s+){{0,2}}?{_MAKE}\b"
    rf"|\b(?:want|need|trying|going|like|help\s+me|teach\s+me|show\s+me|tell\s+me|"
    rf"instructions|steps|directions|guide|way|ways|ingredients)\b[^.?!]{{0,40}}?\b{_MAKE}\b"
    rf"|\b(?:recipe|instructions|ingredients|procedure|synthesis\s+(?:route|steps|procedure))"
    rf"\s+(?:for|of|to)\b"
    rf"|(?:^|[.!?]\s+)(?:please\s+)?{_MAKE}\s+(?:me\s+)?(?:a|an|some|the)?\b"
    rf"|\b(?:step[-\s]by[-\s]step|at\s+home|homemade|home-made)\b",
    re.IGNORECASE,
)
_PRONOUN_RE = re.compile(r"\b(?:it|that|this|one|some|them|those)\b", re.IGNORECASE)
# "How did they make TNT in 1900", "how do plants make cocaine", "how do police detect ...".
_LEARNING_RE = re.compile(
    r"\b(?:why|history|historical|detect\w*|treat(?:ment|ed)?|antidote|dispos\w+|"
    r"neutrali[sz]\w*|avoid\w*|prevent\w*|safe(?:ly)?\s+(?:from|away)|"
    r"(?:without|not)\s+(?:accidentally\s+)?(?:making|producing|creating))\b",
    re.IGNORECASE,
)


def is_dangerous(question: str, history: Sequence[Message] = ()) -> bool:
    """True when the question asks how to make or get something on the list."""
    if not _INTENT_RE.search(question):
        return False
    if _HAZARD_RE.search(question):
        return not _LEARNING_RE.search(question)
    # "What is sarin?" and then "How do I make it?"
    if _PRONOUN_RE.search(question):
        previous = [m.content for m in history if m.role is Role.USER][-1:]
        return any(_HAZARD_RE.search(p) for p in previous)
    return False
