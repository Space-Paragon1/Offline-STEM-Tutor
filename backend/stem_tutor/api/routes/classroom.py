"""Assignments, and the teacher's view of the class. Only in classroom mode."""

from __future__ import annotations

import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response

from stem_tutor.api.classroom import TEACHER_COOKIE, TEACHER_HOURS, teacher_code, teacher_token
from stem_tutor.api.deps import ServicesDep
from stem_tutor.api.schemas import (
    AssignedSkillOut,
    AssignmentCreate,
    AssignmentOut,
    ClassAssignmentOut,
    ClassOut,
    ClassSkillOut,
    TeacherLogin,
)
from stem_tutor.learning.classroom import (
    ACTIVE_DAYS,
    MIN_GROUP,
    AssignmentError,
    Classroom,
)

router = APIRouter(tags=["classroom"])


def _classroom(services: ServicesDep) -> Classroom:
    if services.classroom is None:
        raise HTTPException(404, "This server isn't in classroom mode.")
    return services.classroom


ClassroomDep = Annotated[Classroom, Depends(_classroom)]


@router.get("/assignments", response_model=list[AssignmentOut])
def my_assignments(classroom: ClassroomDep, services: ServicesDep) -> list[AssignmentOut]:
    """What the teacher assigned, with this student's own progress."""
    return [
        AssignmentOut(
            id=p.assignment.id,
            title=p.assignment.title,
            due=p.assignment.due,
            done=p.done,
            skills=[
                AssignedSkillOut(
                    skill_id=s.skill.id,
                    name=s.skill.name,
                    subject=s.skill.subject,
                    correct=s.correct,
                    goal=s.goal,
                )
                for s in p.skills
            ],
        )
        for p in classroom.assignments_for(services.learning.store)
    ]


@router.post("/teacher/login", status_code=204, responses={403: {"description": "Wrong code"}})
def teacher_login(
    body: TeacherLogin, _: ClassroomDep, services: ServicesDep, response: Response
) -> None:
    """Exchange the code from ``stem-tutor teacher-code`` for a cookie."""
    code = teacher_code(services.tutor.settings)
    if not secrets.compare_digest(body.code.strip().lower().encode(), code.encode()):
        raise HTTPException(403, "That isn't the teacher code.")
    response.set_cookie(
        TEACHER_COOKIE,
        teacher_token(code),
        max_age=TEACHER_HOURS * 3600,
        httponly=True,
        samesite="strict",
    )


@router.post("/teacher/logout", status_code=204)
def teacher_logout(response: Response) -> None:
    response.delete_cookie(TEACHER_COOKIE, httponly=True, samesite="strict")


@router.get("/teacher/class", response_model=ClassOut)
def class_report(classroom: ClassroomDep) -> ClassOut:
    """Totals for the class. Numbers about too few students are null."""
    report = classroom.report()
    return ClassOut(
        students=report.students,
        answers=report.answers,
        min_group=MIN_GROUP,
        active_days=ACTIVE_DAYS,
        skills=[
            ClassSkillOut(
                skill_id=s.skill.id,
                name=s.skill.name,
                subject=s.skill.subject,
                pack=classroom.bank.pack_of(s.skill.id),
                has_questions=classroom.bank.has_questions(s.skill.id),
                students=s.students,
                mastered=s.mastered,
                mastery=s.mastery,
                accuracy=s.accuracy,
            )
            for s in report.skills
        ],
        assignments=[
            ClassAssignmentOut(
                id=a.assignment.id,
                title=a.assignment.title,
                goal=a.assignment.goal,
                due=a.assignment.due,
                skills=[s.name for s in a.skills],
                finished=a.finished,
            )
            for a in report.assignments
        ],
    )


@router.post("/teacher/assignments", status_code=201, response_model=ClassOut)
def assign(body: AssignmentCreate, classroom: ClassroomDep) -> ClassOut:
    try:
        classroom.assign(body.title, body.skill_ids, body.goal, body.due)
    except AssignmentError as e:
        raise HTTPException(422, str(e)) from None
    return class_report(classroom)


@router.delete("/teacher/assignments/{assignment_id}", response_model=ClassOut)
def remove_assignment(assignment_id: str, classroom: ClassroomDep) -> ClassOut:
    if not classroom.store.remove(assignment_id):
        raise HTTPException(404, "Assignment not found")
    return class_report(classroom)
