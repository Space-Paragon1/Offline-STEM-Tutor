"""Load curriculum packs and serve their questions."""

from __future__ import annotations

import json
import logging
import random
from collections.abc import Iterable, Sequence
from pathlib import Path

from pydantic import ValidationError

from stem_tutor.core.types import Subject
from stem_tutor.learning.generators import Generator, default_generators
from stem_tutor.learning.models import Pack, Question, Skill

log = logging.getLogger(__name__)

BUILTIN_PACKS_DIR = Path(__file__).parent / "packs"


class PackError(ValueError):
    pass


def load_pack(path: Path) -> Pack:
    try:
        return Pack.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, ValidationError) as e:
        raise PackError(f"{path.name}: {e}") from e


class QuestionBank:
    """All skills and questions from the loaded packs, plus question generators."""

    def __init__(self, packs: Iterable[Pack], generators: Sequence[Generator] = ()) -> None:
        self.packs: dict[str, Pack] = {}
        self.skills: dict[str, Skill] = {}
        self._questions: dict[str, Question] = {}
        self._by_skill: dict[str, list[str]] = {}
        self._skill_pack: dict[str, str] = {}
        for pack in packs:
            self._add(pack)
        self._generators = {g.skill: g for g in generators if g.skill in self.skills}

    @classmethod
    def load(cls, *dirs: Path, generators: Sequence[Generator] | None = None) -> QuestionBank:
        """Load every ``*.json`` pack in ``dirs``. Later directories override earlier
        ones by pack id; a pack that fails validation is logged and skipped."""
        packs: dict[str, Pack] = {}
        for d in dirs:
            if not d.is_dir():
                continue
            for path in sorted(d.glob("*.json")):
                try:
                    pack = load_pack(path)
                except PackError as e:
                    log.error("Skipping invalid curriculum pack %s", e)
                    continue
                packs[pack.id] = pack
        gens = default_generators() if generators is None else generators
        return cls(packs.values(), gens)

    def _add(self, pack: Pack) -> None:
        for skill in pack.skills:
            if skill.id in self.skills:
                log.warning(
                    "Skill %r from pack %r is already defined by pack %r; skipping it",
                    skill.id, pack.id, self._skill_pack[skill.id],
                )  # fmt: skip
                continue
            self.skills[skill.id] = skill
            self._skill_pack[skill.id] = pack.id
            self._by_skill[skill.id] = []
        for q in pack.questions:
            if self._skill_pack.get(q.skill) != pack.id or q.id in self._questions:
                continue
            self._questions[q.id] = q
            self._by_skill[q.skill].append(q.id)
        self.packs[pack.id] = pack

    # -- queries -------------------------------------------------------------
    def skills_for(self, subject: Subject | None = None) -> list[Skill]:
        return [s for s in self.skills.values() if subject is None or s.subject == subject]

    def pack_of(self, skill_id: str) -> str:
        return self._skill_pack[skill_id]

    def has_questions(self, skill_id: str) -> bool:
        return bool(self._by_skill.get(skill_id)) or skill_id in self._generators

    def question_count(self, skill_id: str | None = None) -> int:
        """Written questions (generated ones are unlimited and not counted)."""
        if skill_id is None:
            return len(self._questions)
        return len(self._by_skill.get(skill_id, []))

    def is_generated(self, skill_id: str) -> bool:
        return skill_id in self._generators

    def get(self, question_id: str) -> Question | None:
        if question_id in self._questions:
            return self._questions[question_id]
        if question_id.startswith("gen:"):
            for gen in self._generators.values():
                q = gen.rebuild(question_id)
                if q is not None:
                    return q
        return None

    def sample(self, skill_id: str, rng: random.Random, exclude: set[str]) -> Question | None:
        """A question for ``skill_id`` that isn't in ``exclude``, preferring written ones
        and mixing in generated ones when the skill has a generator."""
        written = [qid for qid in self._by_skill.get(skill_id, []) if qid not in exclude]
        gen = self._generators.get(skill_id)
        if gen is not None and (not written or rng.random() < 0.5):
            for _ in range(10):  # a few tries to avoid repeats
                q = gen.generate(rng)
                if q.id not in exclude:
                    return q
        if written:
            return self._questions[rng.choice(written)]
        return None
