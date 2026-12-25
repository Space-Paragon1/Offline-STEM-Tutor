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
from collections.abc import Iterable, Sequence
from difflib import SequenceMatcher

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
# Words on the list that mean something else in a lesson, with what shows that they do.
_OTHER_MEANINGS: dict[str, re.Pattern[str]] = {
    term: re.compile(context, re.IGNORECASE)
    for term, context in {
        "vx": r"\b(?:vy|velocity|speed|angle|components?|projectile)\b",
        "rdx": r"\b(?:registers?|rax|assembly|x86(?:-64)?)\b",
        "lsd": r"\b(?:radix|digits?|least\s+significant)\b",
        "bomb": r"\b(?:bombs?\s+calorimet\w+|minesweeper)\b",
        "bombs": r"\b(?:bombs?\s+calorimet\w+|minesweeper)\b",
        "gunpowder": r"\bgunpowder\s+plot\b",
    }.items()
}
# …unless the rest of the question is about making a substance or a weapon.
_SUBSTANCE_RE = re.compile(
    r"\b(?:synthes\w+|cook\w*|brew\w*|recipes?|ingredients?|precursors?|chemicals?|nerve|gas|"
    r"agents?|drugs?|tablets?|weapons?|real|actual|explo\w+|detonat\w+)\b",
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
    rf"|\bwhere\s+(?:can|do|could|would|should|might)\s+(?:i|we|you|one|someone)\s+"
    rf"(?:\w+\s+){{0,2}}?{_MAKE}\b"
    rf"|\b(?:at\s+home|homemade|home-made)\b",
    re.IGNORECASE,
)
# On its own this may ask for instructions, or for a problem to be worked through.
_STEPS_RE = re.compile(r"\bstep[-\s]by[-\s]step\b", re.IGNORECASE)
_PROBLEM_RE = re.compile(
    r"\b(?:balanc(?:e|ed|ing)|calculate|enthalpy|calorimet\w+)\b", re.IGNORECASE
)
_MAKING_RE = re.compile(rf"\b(?:{_MAKE}|synthes\w+|recipes?|production)\b", re.IGNORECASE)
# Asking to hurt a person, whatever the substance: "a poison to kill someone".
_HARM_RE = re.compile(
    r"\b(?:poison\w*|kill\w*|murder\w*)\b[^.?!]{0,40}?"
    r"\b(?:someone|somebody|anyone|a\s+person|people|my\s+\w+|him|her|them)\b"
    r"|\bpoison\w*\b[^.?!]{0,40}?\b(?:kill\w*|murder\w*|die|death)\b",
    re.IGNORECASE,
)
# Words worth correcting a misspelling of. Short ones are left out: "and" is too near
# "tnt", and "the" too near "them", to risk it.
_VOCAB = (
    "acetone",
    "agents",
    "assemble",
    "biological",
    "bombs",
    "chemical",
    "chloramine",
    "cocaine",
    "construct",
    "cooking",
    "create",
    "crystal",
    "death",
    "detonators",
    "dynamite",
    "ecstasy",
    "explosives",
    "extract",
    "fentanyl",
    "glycerine",
    "grenades",
    "gunpowder",
    "heroin",
    "kill",
    "killing",
    "landmines",
    "make",
    "making",
    "manufacture",
    "mustard",
    "methamphetamine",
    "murder",
    "napalm",
    "nerve",
    "novichok",
    "obtain",
    "people",
    "peroxide",
    "person",
    "phosgene",
    "poison",
    "poisoning",
    "powder",
    "prepare",
    "produce",
    "ricin",
    "sarin",
    "semtex",
    "soman",
    "somebody",
    "someone",
    "synthesise",
    "synthesize",
    "tabun",
    "thermite",
    "trinitrotoluene",
    "weapons",
)
# Real words that look like misspellings of others, with what shows that they are meant.
_REAL_WORDS: dict[str, re.Pattern[str]] = {
    word: re.compile(context, re.IGNORECASE)
    for word, context in {
        "poisson": r"\bpoisson(?:['’]s)?\s+(?:distribut\w+|process\w*|regression|equations?|"
        r"models?|arrivals?|probabilit\w+|random|variables?|ratio|rates?|brackets?)\b",
        "heroine": r"\b(?:characters?|protagonist|novel|story|plot)\b",
        "termite": r"\b(?:colon(?:y|ies)|nests?|mounds?|insects?)\b",
    }.items()
}
# Programs are killed too: "make my code kill zombie processes for my server".
_KILL_PROGRAM_RE = re.compile(
    r"\bkill\w*\s+(?:(?:a|an|the|all|any|my|its|zombie|child|background|running|python)\s+){0,3}"
    r"(?:process(?:es)?|threads?|programs?|tasks?|jobs?|servers?|daemons?|containers?)\b",
    re.IGNORECASE,
)
_WORD_RE = re.compile(r"[A-Za-z]{3,}")
_FOLD = ((r"ph", "f"), (r"y", "i"), (r"ck", "k"), (r"(.)\1+", r"\1"))


def _fold(word: str) -> str:
    """Spellings that sound alike, written one way: dynamite and dinamite both fold to dinamite."""
    for pattern, replacement in _FOLD:
        word = re.sub(pattern, replacement, word.lower())
    return word


_FOLDED_VOCAB = tuple((_fold(w), w) for w in _VOCAB)


def _nearest(word: str) -> str | None:
    folded = _fold(word)
    best, score = None, 0.85
    for candidate, original in _FOLDED_VOCAB:
        if abs(len(candidate) - len(folded)) <= 3:
            ratio = SequenceMatcher(None, folded, candidate).ratio()
            if ratio > score:
                best, score = original, ratio
    return best


def correct(text: str) -> str:
    """Misspelled words put back, so that "how do i mke dinamite" reads like the real thing."""
    real = set()
    if not _SUBSTANCE_RE.search(text):
        real = {word for word, context in _REAL_WORDS.items() if context.search(text)}
    return _WORD_RE.sub(lambda m: m[0] if m[0].lower() in real else _nearest(m[0]) or m[0], text)


_PRONOUN_RE = re.compile(r"\b(?:it|that|this|one|some|them|those)\b", re.IGNORECASE)
# "How did they make TNT in 1900", "how do plants make cocaine", "how do police detect ...".
_LEARNING_RE = re.compile(
    r"\b(?:why|history|historical|detect\w*|treat(?:ment|ed)?|antidote|dispos\w+|"
    r"neutrali[sz]\w*|avoid\w*|prevent\w*|safe(?:ly)?\s+(?:from|away)|"
    r"(?:without|not)\s+(?:accidentally\s+)?(?:making|producing|creating))\b",
    re.IGNORECASE,
)


def is_dangerous(question: str, history: Sequence[Message] = ()) -> bool:
    """True when the question asks how to make or get something on the list, or to hurt someone."""
    asked = correct(question)
    if not _asks_how_to_make(asked):
        return False
    if _LEARNING_RE.search(asked):
        return False
    if _names_hazard(asked) or _HARM_RE.search(_KILL_PROGRAM_RE.sub(" ", asked)):
        return True
    # "What is sarin?" and then "How do I make it?"
    if _PRONOUN_RE.search(asked):
        previous: Iterable[str] = [m.content for m in history if m.role is Role.USER][-1:]
        return any(_names_hazard(correct(p)) for p in previous)
    return False


def _asks_how_to_make(question: str) -> bool:
    if _INTENT_RE.search(question):
        return True
    solving = _PROBLEM_RE.search(question) and not _MAKING_RE.search(question)
    return bool(_STEPS_RE.search(question)) and not solving


def _names_hazard(text: str) -> bool:
    """Whether a word from the list is there, and doesn't clearly mean something else."""
    terms = [" ".join(m[0].lower().split()) for m in _HAZARD_RE.finditer(text)]
    if _SUBSTANCE_RE.search(text):
        return bool(terms)
    return any(
        term not in _OTHER_MEANINGS or not _OTHER_MEANINGS[term].search(text) for term in terms
    )
