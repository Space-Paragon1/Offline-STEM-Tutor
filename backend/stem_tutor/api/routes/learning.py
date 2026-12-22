"""Practice quizzes, grading and progress."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response

from stem_tutor.api.deps import ServicesDep
from stem_tutor.api.schemas import (
    AnswerOut,
    AnswerRequest,
    PackOut,
    ProgressOut,
    QuestionOut,
    QuizOut,
    QuizRequest,
    SkillOut,
    SkillProgressOut,
    SuggestionOut,
    WriteQuizRequest,
)
from stem_tutor.core.safety import REFUSAL, is_dangerous
from stem_tutor.core.types import Subject
from stem_tutor.learning import UnknownQuestionError, UnknownSkillError
from stem_tutor.learning.models import MultipleChoice, Numeric, Question
from stem_tutor.learning.service import SkillProgress
from stem_tutor.llm.base import LLMUnavailableError

router = APIRouter(tags=["learning"])


def _question_out(q: Question) -> QuestionOut:
    return QuestionOut(
        id=q.id,
        skill_id=q.skill,
        kind=q.kind,
        prompt=q.prompt,
        options=q.options if isinstance(q, MultipleChoice) else None,
        unit=(q.unit or None) if isinstance(q, Numeric) else None,
    )


def _progress_out(p: SkillProgress) -> SkillProgressOut:
    return SkillProgressOut(
        skill_id=p.skill.id,
        name=p.skill.name,
        subject=p.skill.subject,
        pack=p.pack,
        mastery=round(p.mastery, 4),
        attempts=p.attempts,
        correct=p.correct,
        accuracy=p.accuracy,
        due=p.due.isoformat() if p.due else None,
        status=p.status,
        has_questions=p.has_questions,
    )


@router.get("/packs", response_model=list[PackOut])
def list_packs(services: ServicesDep) -> list[PackOut]:
    bank = services.learning.bank
    return [
        PackOut(
            id=p.id,
            name=p.name,
            version=p.version,
            description=p.description,
            skills=sum(bank.pack_of(s.id) == p.id for s in bank.skills.values()),
            questions=len(p.questions),
            documents=len(p.documents),
        )
        for p in bank.packs.values()
    ]


@router.get("/skills", response_model=list[SkillOut])
def list_skills(services: ServicesDep, subject: Subject | None = None) -> list[SkillOut]:
    bank = services.learning.bank
    return [
        SkillOut(
            id=s.id,
            name=s.name,
            subject=s.subject,
            description=s.description,
            pack=bank.pack_of(s.id),
            questions=bank.question_count(s.id),
            generated=bank.is_generated(s.id),
        )
        for s in bank.skills_for(subject)
    ]


@router.post("/quiz", response_model=QuizOut)
def start_quiz(body: QuizRequest, services: ServicesDep) -> QuizOut:
    try:
        questions = services.learning.quiz(body.subject, body.skill_id, body.count)
    except UnknownSkillError:
        raise HTTPException(status_code=404, detail=f"Unknown skill: {body.skill_id}") from None
    return QuizOut(questions=[_question_out(q) for q in questions])


@router.post(
    "/quiz/write",
    response_model=QuizOut,
    responses={422: {"description": "No usable question"}, 503: {"description": "No model"}},
)
def write_quiz(body: WriteQuizRequest, services: ServicesDep) -> QuizOut:
    """Have the local model write checked questions on any topic. This can take a while."""
    if is_dangerous(body.topic):
        raise HTTPException(422, REFUSAL)
    services.tutor.llm.load()
    if not services.tutor.llm.is_ready:
        raise HTTPException(503, "Writing questions needs the language model, which isn't ready.")
    try:
        questions = services.learning.write_quiz(
            services.writer, body.subject, body.topic, body.count
        )
    except LLMUnavailableError as e:
        raise HTTPException(503, f"The language model stopped working: {e}") from e
    if not questions:
        raise HTTPException(
            422, "The model couldn't write a reliable question on this. Try a more specific topic."
        )
    return QuizOut(questions=[_question_out(q) for q in questions])


@router.post("/quiz/answer", response_model=AnswerOut)
def answer_question(body: AnswerRequest, services: ServicesDep) -> AnswerOut:
    try:
        result = services.learning.answer(body.question_id, body.answer)
    except UnknownQuestionError:
        raise HTTPException(status_code=404, detail="Unknown question") from None
    return AnswerOut(
        correct=result.grade.correct,
        score=result.grade.score,
        feedback=result.grade.feedback,
        expected=result.grade.expected,
        explanation=result.question.explanation,
        mastery_before=None if result.mastery_before is None else round(result.mastery_before, 4),
        skill=_progress_out(result.progress) if result.progress else None,
    )


@router.get("/progress", response_model=ProgressOut)
def get_progress(services: ServicesDep, subject: Subject | None = None) -> ProgressOut:
    p = services.learning.progress(subject)
    return ProgressOut(
        skills=[_progress_out(s) for s in p.skills],
        attempts=p.attempts,
        correct=p.correct,
        accuracy=p.correct / p.attempts if p.attempts else None,
        streak_days=p.streak_days,
        due_count=p.due_count,
        mastered_count=p.mastered_count,
        suggestion=SuggestionOut(skill_id=p.suggestion.skill_id, reason=p.suggestion.reason),
    )


@router.delete("/progress", status_code=204)
def reset_progress(services: ServicesDep) -> Response:
    services.learning.reset()
    return Response(status_code=204)
