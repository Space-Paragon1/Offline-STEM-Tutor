"""Curriculum pack, skill and question models.

A *pack* is a versioned JSON bundle of skills and questions, for example
``intro-chemistry``. Packs ship inside the package and can also be dropped into
``<data_dir>/packs``. Every question tests exactly one skill.
"""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from stem_tutor.core.types import Subject

_ID = r"^[a-z0-9][a-z0-9-]*$"
_SEMVER = r"^\d+\.\d+\.\d+$"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Skill(_Model):
    id: str = Field(pattern=_ID)
    name: str = Field(min_length=1)
    subject: Subject
    description: str = ""


class _QuestionBase(_Model):
    id: str = Field(min_length=1)
    skill: str
    prompt: str = Field(min_length=1)
    explanation: str = ""


class MultipleChoice(_QuestionBase):
    kind: Literal["multiple_choice"] = "multiple_choice"
    options: list[str] = Field(min_length=2, max_length=6)
    answer: int = Field(ge=0, description="Index of the correct option.")

    @model_validator(mode="after")
    def _answer_in_range(self) -> MultipleChoice:
        if self.answer >= len(self.options):
            raise ValueError(f"{self.id}: answer index {self.answer} is out of range")
        if len(set(self.options)) != len(self.options):
            raise ValueError(f"{self.id}: options must be distinct")
        return self


class Numeric(_QuestionBase):
    kind: Literal["numeric"] = "numeric"
    answer: float
    unit: str = Field("", description='Expected unit, e.g. "g/mol" or "mol/L"; "" if none.')
    tolerance: float = Field(0.01, ge=0, description="Relative tolerance (0.01 = 1%).")
    abs_tolerance: float = Field(0.0, ge=0, description="Absolute tolerance, e.g. for pH.")


class RubricItem(_Model):
    """One idea a good answer must contain. Matches if any phrase appears.

    Phrases match at the start of a word, so ``"stabili"`` matches *stabilised*,
    *stabilized* and *stability*.
    """

    any_of: list[str] = Field(min_length=1)
    weight: float = Field(1.0, gt=0)
    feedback: str = Field(min_length=1, description="Shown when this idea is missing.")


class ShortAnswer(_QuestionBase):
    kind: Literal["short_answer"] = "short_answer"
    rubric: list[RubricItem] = Field(min_length=1)
    pass_score: float = Field(0.6, gt=0, le=1)
    sample_answer: str = Field(min_length=1)


Question = Annotated[MultipleChoice | Numeric | ShortAnswer, Field(discriminator="kind")]
QUESTION_ADAPTER: TypeAdapter[MultipleChoice | Numeric | ShortAnswer] = TypeAdapter(Question)
QuestionKind = Literal["multiple_choice", "numeric", "short_answer"]


class PackDocument(_Model):
    """A short reading note that comes with a pack and can be searched and cited."""

    name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9 _-]*\.(md|txt)$", max_length=80)
    text: str = Field(min_length=1, max_length=200_000)


class Pack(_Model):
    id: str = Field(pattern=_ID)
    name: str = Field(min_length=1)
    version: str = Field(pattern=_SEMVER)
    description: str = ""
    skills: list[Skill] = Field(min_length=1)
    questions: list[Question] = Field(default_factory=list)
    documents: list[PackDocument] = Field(default_factory=list)

    @model_validator(mode="after")
    def _consistent(self) -> Pack:
        skill_ids = [s.id for s in self.skills]
        if len(set(skill_ids)) != len(skill_ids):
            raise ValueError("skill ids must be unique within a pack")
        question_ids = [q.id for q in self.questions]
        dupes = {i for i in question_ids if question_ids.count(i) > 1}
        if dupes:
            raise ValueError(f"duplicate question ids: {sorted(dupes)}")
        names = [d.name.lower() for d in self.documents]
        if len(set(names)) != len(names):
            raise ValueError("document names must be unique within a pack")
        for q in self.questions:
            if q.skill not in skill_ids:
                raise ValueError(f"question {q.id} uses unknown skill {q.skill!r}")
            if m := re.match(r"^(gen|ai):", q.id):
                raise ValueError(f"question id {q.id} uses the reserved {m[0]!r} prefix")
        return self
