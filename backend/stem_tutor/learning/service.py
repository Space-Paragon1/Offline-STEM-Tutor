"""Practice sessions: pick questions, grade answers, track mastery and reviews.

``Learning`` ties the pieces together and, like ``Tutor``, knows nothing about
HTTP, so the API, the CLI and the tests all use it directly.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from stem_tutor.core.types import Subject
from stem_tutor.learning import bkt
from stem_tutor.learning.bank import QuestionBank
from stem_tutor.learning.fsrs import Card, Scheduler, rating_for
from stem_tutor.learning.grading import Grade, grade
from stem_tutor.learning.models import Question, Skill
from stem_tutor.learning.writer import AI_PREFIX, QuizWriter
from stem_tutor.storage.learning import LearningStore, SkillState

SkillStatus = Literal["new", "learning", "due", "mastered"]
MAX_QUIZ_LENGTH = 20
# Below this mastery, keep working on a skill before suggesting a new one.
FOCUS_THRESHOLD = 0.6


class UnknownSkillError(KeyError):
    pass


class UnknownQuestionError(KeyError):
    pass


@dataclass(frozen=True)
class SkillProgress:
    skill: Skill
    pack: str
    mastery: float  # P(known) from BKT
    attempts: int
    correct: int
    due: datetime | None
    status: SkillStatus
    has_questions: bool

    @property
    def accuracy(self) -> float | None:
        return self.correct / self.attempts if self.attempts else None


@dataclass(frozen=True)
class Suggestion:
    skill_id: str | None
    reason: str


@dataclass(frozen=True)
class Progress:
    skills: list[SkillProgress]
    attempts: int
    correct: int
    streak_days: int
    due_count: int
    mastered_count: int
    suggestion: Suggestion


@dataclass(frozen=True)
class AnswerResult:
    question: Question
    grade: Grade
    # None for model-written questions, which don't count towards mastery.
    mastery_before: float | None = None
    progress: SkillProgress | None = None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def streak(days: set[date], today: date) -> int:
    """Consecutive practice days ending today, or yesterday if today has none yet."""
    day = today if today in days else today - timedelta(days=1)
    count = 0
    while day in days:
        count += 1
        day -= timedelta(days=1)
    return count


class Learning:
    def __init__(
        self,
        bank: QuestionBank,
        store: LearningStore,
        scheduler: Scheduler | None = None,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        self.bank = bank
        self.store = store
        self.scheduler = scheduler or Scheduler()
        self.clock = clock

    # -- skills and progress -------------------------------------------------
    def _progress_for(self, skill: Skill, state: SkillState | None, now: datetime) -> SkillProgress:
        if state is None:
            mastery, attempts, correct, due = bkt.DEFAULT.p_init, 0, 0, None
            status: SkillStatus = "new"
        else:
            mastery, attempts, correct = state.p_known, state.attempts, state.correct
            due = state.card.due
            if due is not None and due <= now:
                status = "due"
            elif mastery >= bkt.MASTERY_THRESHOLD:
                status = "mastered"
            else:
                status = "learning"
        return SkillProgress(
            skill=skill,
            pack=self.bank.pack_of(skill.id),
            mastery=mastery,
            attempts=attempts,
            correct=correct,
            due=due,
            status=status,
            has_questions=self.bank.has_questions(skill.id),
        )

    def skill_progress(self, subject: Subject | None = None) -> list[SkillProgress]:
        now = self.clock()
        states = self.store.all()
        return [self._progress_for(s, states.get(s.id), now) for s in self.bank.skills_for(subject)]

    def progress(self, subject: Subject | None = None) -> Progress:
        skills = self.skill_progress(subject)
        attempts, correct = self.store.totals()
        if subject is not None:
            attempts = sum(s.attempts for s in skills)
            correct = sum(s.correct for s in skills)
        today = self.clock().astimezone().date()
        return Progress(
            skills=skills,
            attempts=attempts,
            correct=correct,
            streak_days=streak(self.store.practice_days(), today),
            due_count=sum(s.status == "due" for s in skills),
            mastered_count=sum(s.status == "mastered" for s in skills),
            suggestion=self._suggest(skills),
        )

    @staticmethod
    def _suggest(skills: list[SkillProgress]) -> Suggestion:
        practicable = [s for s in skills if s.has_questions]
        if not practicable:
            return Suggestion(None, "No practice questions are installed for this subject yet.")
        due = sorted(
            (s for s in practicable if s.status == "due"),
            key=lambda s: s.due.timestamp() if s.due else 0.0,
        )
        if due:
            return Suggestion(due[0].skill.id, f"{due[0].skill.name} is due for review.")
        learning = [s for s in practicable if s.status == "learning"]
        new = [s for s in practicable if s.status == "new"]
        weakest = min(learning, key=lambda s: s.mastery) if learning else None
        if weakest is not None and (weakest.mastery < FOCUS_THRESHOLD or not new):
            return Suggestion(
                weakest.skill.id,
                f"{weakest.skill.name} is your weakest skill so far "
                f"({round(weakest.mastery * 100)}% mastery).",
            )
        if new:
            return Suggestion(new[0].skill.id, f"Start something new: {new[0].skill.name}.")
        return Suggestion(None, "Everything is mastered. Come back when reviews are due.")

    # -- quizzes ---------------------------------------------------------------
    def quiz(
        self,
        subject: Subject | None = None,
        skill_id: str | None = None,
        count: int = 5,
        rng: random.Random | None = None,
    ) -> list[Question]:
        """Questions for one skill, or a smart mix: due skills first, then the weakest."""
        rng = rng or random.Random()
        count = max(1, min(count, MAX_QUIZ_LENGTH))
        if skill_id is not None:
            if skill_id not in self.bank.skills:
                raise UnknownSkillError(skill_id)
            targets = [skill_id]
        else:
            targets = self._mix_targets(subject)
        questions: list[Question] = []
        seen: set[str] = set()
        exhausted: set[str] = set()
        turn = 0
        # Round-robin over the target skills until we have enough or run out.
        while len(questions) < count and len(exhausted) < len(targets):
            target = targets[turn % len(targets)]
            turn += 1
            if target in exhausted:
                continue
            q = self.bank.sample(target, rng, seen)
            if q is None:
                exhausted.add(target)
                continue
            questions.append(q)
            seen.add(q.id)
        return questions

    def _mix_targets(self, subject: Subject | None) -> list[str]:
        ranked = sorted(
            (s for s in self.skill_progress(subject) if s.has_questions),
            key=lambda s: (s.status != "due", s.status == "mastered", s.mastery),
        )
        return [s.skill.id for s in ranked[:3]]

    def write_quiz(
        self, writer: QuizWriter, subject: Subject, topic: str, count: int
    ) -> list[Question]:
        """Have the model write questions on ``topic``, and keep them for grading."""
        questions = writer.write(subject, topic, count)
        self.store.save_written(questions)
        return questions

    # -- answers ---------------------------------------------------------------
    def answer(self, question_id: str, answer: str) -> AnswerResult:
        if question_id.startswith(AI_PREFIX):
            written = self.store.written(question_id)
            if written is None:
                raise UnknownQuestionError(question_id)
            return AnswerResult(written, grade(written, answer))
        question = self.bank.get(question_id)
        if question is None:
            raise UnknownQuestionError(question_id)
        result = grade(question, answer)
        now = self.clock()

        old = self.store.get(question.skill)
        p_before = old.p_known if old else bkt.DEFAULT.p_init
        params = bkt.PARAMS_BY_KIND[question.kind]
        rating = rating_for(result.correct, result.score)
        card = self.scheduler.review(old.card if old else Card(), rating, now)
        new = SkillState(
            skill_id=question.skill,
            p_known=bkt.update(p_before, result.correct, params),
            attempts=(old.attempts if old else 0) + 1,
            correct=(old.correct if old else 0) + int(result.correct),
            card=card,
        )
        self.store.record(new, question_id, result.correct, result.score, answer[:2000], now)
        skill = self.bank.skills[question.skill]
        return AnswerResult(question, result, p_before, self._progress_for(skill, new, now))

    def reset(self) -> None:
        self.store.reset()
