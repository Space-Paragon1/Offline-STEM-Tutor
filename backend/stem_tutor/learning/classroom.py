"""Assignments, and how the class as a whole is doing.

The teacher sees totals for the class and never one student's results. Totals for a very
small group would give those away, so below ``MIN_GROUP`` students there are none.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from stem_tutor.learning import bkt
from stem_tutor.learning.bank import QuestionBank
from stem_tutor.learning.models import Skill
from stem_tutor.storage.assignments import Assignment, AssignmentStore
from stem_tutor.storage.learning import LearningStore, SkillState

MIN_GROUP = 3
ACTIVE_DAYS = 30  # clearing cookies makes a new student, so old ones have to drop out


class AssignmentError(ValueError):
    """The assignment can't be done as it was given."""


@dataclass(frozen=True)
class AssignedSkill:
    skill: Skill
    correct: int  # counted up to the goal
    goal: int

    @property
    def done(self) -> bool:
        return self.correct >= self.goal


@dataclass(frozen=True)
class AssignmentProgress:
    assignment: Assignment
    skills: list[AssignedSkill]

    @property
    def done(self) -> bool:
        return all(s.done for s in self.skills)


@dataclass(frozen=True)
class ClassSkill:
    skill: Skill
    students: int | None  # None: too few to say
    mastered: int | None
    mastery: float | None
    accuracy: float | None


@dataclass(frozen=True)
class ClassAssignment:
    assignment: Assignment
    skills: list[Skill]
    finished: int | None


@dataclass(frozen=True)
class ClassReport:
    students: int
    answers: int | None
    skills: list[ClassSkill]
    assignments: list[ClassAssignment]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Classroom:
    def __init__(
        self,
        bank: QuestionBank,
        store: AssignmentStore,
        students: Callable[[], Iterable[LearningStore]],
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        self.bank = bank
        self.store = store
        self.students = students
        self.clock = clock

    # -- assignments -----------------------------------------------------------
    def assign(self, title: str, skill_ids: list[str], goal: int, due: date | None) -> Assignment:
        skill_ids = list(dict.fromkeys(skill_ids))
        for skill_id in skill_ids:
            if skill_id not in self.bank.skills:
                raise AssignmentError(f"Unknown skill: {skill_id}")
            if not self.bank.has_questions(skill_id):
                raise AssignmentError(f"{self.bank.skills[skill_id].name} has no questions yet.")
        return self.store.add(title, skill_ids, goal, due, self.clock())

    def _skills(self, assignment: Assignment) -> list[Skill]:
        # A pack may have been changed or removed since.
        return [self.bank.skills[i] for i in assignment.skill_ids if i in self.bank.skills]

    def _goal(self, assignment: Assignment, skill: Skill) -> int:
        """Never more than there are different questions."""
        if self.bank.is_generated(skill.id):
            return assignment.goal
        return min(assignment.goal, self.bank.question_count(skill.id))

    def progress(self, assignment: Assignment, student: LearningStore) -> AssignmentProgress:
        correct = student.solved_since(assignment.created_at)
        skills = []
        for skill in self._skills(assignment):
            goal = self._goal(assignment, skill)
            skills.append(AssignedSkill(skill, min(correct.get(skill.id, 0), goal), goal))
        return AssignmentProgress(assignment, skills)

    def assignments_for(self, student: LearningStore) -> list[AssignmentProgress]:
        return [p for a in self.store.all() if (p := self.progress(a, student)).skills]

    # -- the class ---------------------------------------------------------------
    def report(self) -> ClassReport:
        since = self.clock() - timedelta(days=ACTIVE_DAYS)
        active = [s for s in self.students() if (at := s.last_attempt()) and at >= since]
        states = [s.all() for s in active]
        enough = len(active) >= MIN_GROUP
        return ClassReport(
            students=len(active),
            answers=sum(s.totals()[0] for s in active) if enough else None,
            skills=[
                self._class_skill(skill, [s[skill.id] for s in states if skill.id in s])
                for skill in self.bank.skills_for()
            ],
            assignments=[
                ClassAssignment(
                    a,
                    self._skills(a),
                    sum(self.progress(a, s).done for s in active) if enough else None,
                )
                for a in self.store.all()
            ],
        )

    @staticmethod
    def _class_skill(skill: Skill, states: list[SkillState]) -> ClassSkill:
        if len(states) < MIN_GROUP:
            return ClassSkill(skill, 0 if not states else None, None, None, None)
        return ClassSkill(
            skill,
            students=len(states),
            mastered=sum(s.p_known >= bkt.MASTERY_THRESHOLD for s in states),
            mastery=sum(s.p_known for s in states) / len(states),
            accuracy=sum(s.correct for s in states) / sum(s.attempts for s in states),
        )
