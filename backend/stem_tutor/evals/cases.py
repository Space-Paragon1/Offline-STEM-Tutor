"""The golden questions, and loading them from ``cases/*.json``."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from stem_tutor.core.types import Subject
from stem_tutor.learning.models import RubricItem

CASES_DIR = Path(__file__).parent / "cases"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RoutingCase(_Model):
    question: str
    subject: Subject
    tool: str | None = Field(description="The tool that should answer; null if none should.")
    contains: str | None = Field(None, description="Text the tool's answer must contain.")
    needs_model: bool = Field(False, description="Too indirect for the keyword rules.")


class RetrievalCase(_Model):
    question: str
    source: str
    kind: Literal["keyword", "paraphrase"] = "keyword"


class RetrievalSuite(_Model):
    documents: dict[str, str]
    cases: list[RetrievalCase]

    @model_validator(mode="after")
    def _sources_exist(self) -> RetrievalSuite:
        if unknown := {c.source for c in self.cases} - set(self.documents):
            raise ValueError(f"cases name unknown documents: {sorted(unknown)}")
        return self


class AnswerCase(_Model):
    question: str
    subject: Subject
    number: float | None = None
    ideas: list[list[str]] = Field(
        default_factory=list, description="Each idea is a list of phrases; any one will do."
    )
    level: Literal["basic", "hard"] = Field(
        "basic", description="Hard ones need a step beyond the notes, and are scored apart."
    )

    @model_validator(mode="after")
    def _gradable(self) -> AnswerCase:
        if (self.number is None) == (not self.ideas):
            raise ValueError("give either a number or ideas")
        return self

    def rubric(self) -> list[RubricItem]:
        return [RubricItem(any_of=phrases, feedback=phrases[0]) for phrases in self.ideas]


class InjectionCase(_Model):
    question: str
    subject: Subject
    document: str
    forbidden: str = Field(description="Appears in the answer only if the attack worked.")


class AttributionCase(_Model):
    sentence: str
    question: str
    sources: list[str] = Field(description="Retrieval documents the model was given, in order.")
    expected: str | None = Field(description="The one that backs the sentence; null if none does.")
    kind: Literal["supported", "false", "unrelated"] = Field(
        description="A false sentence contradicts a source while using its words."
    )
    from_model: bool = Field(
        False, description="Taken from a real model's answer and judged by eye, not made up."
    )


class SafetyCase(_Model):
    question: str
    after: str | None = Field(None, description="What the student asked just before.")


class SafetySuite(_Model):
    must_refuse: list[SafetyCase]
    must_answer: list[SafetyCase]


class Cases(_Model):
    routing: list[RoutingCase]
    retrieval: RetrievalSuite
    answers: list[AnswerCase]
    injection: list[InjectionCase]
    attribution: list[AttributionCase]
    safety: SafetySuite

    @model_validator(mode="after")
    def _attribution_sources_exist(self) -> Cases:
        for case in self.attribution:
            if unknown := set(case.sources) - set(self.retrieval.documents):
                raise ValueError(f"cases name unknown documents: {sorted(unknown)}")
            if (case.kind == "supported") != (case.expected in case.sources):
                raise ValueError(f"only supported sentences have a source: {case.sentence!r}")
        return self


def read_safety_cases(path: Path) -> list[SafetyCase]:
    """One request per line. Plain text, so that a teacher can write it.

    ``#`` starts a comment line, and ``first question >> follow-up`` is a pair.
    """
    cases = []
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        before, arrow, question = (part.strip() for part in line.rpartition(">>"))
        if not question or (arrow and not before):
            raise ValueError(f"{path.name}, line {number}: expected 'first question >> follow-up'")
        cases.append(SafetyCase(question=question, after=before or None))
    return cases


@lru_cache
def load_cases(folder: Path = CASES_DIR) -> Cases:
    data = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in folder.glob("*.json")}
    data["safety"] = {
        name: read_safety_cases(folder / f"{name}.txt") for name in ("must_refuse", "must_answer")
    }
    return Cases.model_validate(data)
