"""The served web app, and classroom mode: students kept apart, shared things locked."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from stem_tutor.api.app import create_app
from stem_tutor.api.classroom import (
    _OWN,
    _SHARED,
    _TEACHER,
    COOKIE,
    TEACHER_COOKIE,
    teacher_code,
)
from stem_tutor.config import Settings
from stem_tutor.learning import BUILTIN_PACKS_DIR, Learning, QuestionBank
from stem_tutor.learning.classroom import Classroom
from stem_tutor.learning.models import MultipleChoice, Numeric
from stem_tutor.llm.fake import FakeProvider
from stem_tutor.rag.hybrid import HybridRetriever
from stem_tutor.storage.assignments import AssignmentStore
from stem_tutor.storage.learning import LearningStore
from stem_tutor.tools.base import default_registry

MakeApp = Callable[..., FastAPI]


@pytest.fixture
def make_app(settings: Settings, retriever: HybridRetriever, tmp_path: Path) -> MakeApp:
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "index.html").write_text("<title>Tutor</title>")

    def make(**changes: object) -> FastAPI:
        return create_app(
            settings.model_copy(update={"ui_dir": ui, **changes}),
            llm=FakeProvider(),
            retriever=retriever,
            tools=default_registry(load_plugins=False),
            preload_model=False,
        )

    return make


@pytest.fixture
def students(make_app: MakeApp) -> Iterator[Callable[[], TestClient]]:
    """Browsers that share one classroom server."""
    app = make_app(classroom=True)
    with TestClient(app):  # runs the app's startup once
        yield lambda: TestClient(app)


def join(new: Callable[[], TestClient]) -> TestClient:
    client = new()
    assert client.get("/").status_code == 200
    return client


def test_the_backend_serves_the_app(make_app: MakeApp) -> None:
    with TestClient(make_app()) as c:
        assert "Tutor" in c.get("/").text
        assert COOKIE not in c.cookies
        assert c.get("/v1/health").json()["classroom"] is False
        assert c.get("/v1/nothing").status_code == 404


def test_without_a_built_app_only_the_api_is_served(make_app: MakeApp, tmp_path: Path) -> None:
    with TestClient(make_app(ui_dir=tmp_path / "missing")) as c:
        assert c.get("/").status_code == 404
        assert c.get("/v1/health").status_code == 200


def test_the_cookie_is_private_and_kept(students: Callable[[], TestClient]) -> None:
    c = students()
    header = c.get("/").headers["set-cookie"]
    assert "HttpOnly" in header
    assert "SameSite=Strict" in header
    assert "set-cookie" not in c.get("/").headers


def test_students_cannot_see_each_others_chats(students: Callable[[], TestClient]) -> None:
    ana, ben = join(students), join(students)
    chat = ana.post("/v1/conversations", json={"subject": "cs", "mode": "explain"}).json()["id"]
    body = {"question": "What is a stack?", "subject": "cs", "conversation_id": chat}
    assert ana.post("/v1/ask/stream", json=body).status_code == 200

    assert ana.get("/v1/conversations").json()[0]["message_count"] == 2
    assert ben.get("/v1/conversations").json() == []
    assert ben.get(f"/v1/conversations/{chat}").status_code == 404
    assert ben.get(f"/v1/conversations/{chat}/export").status_code == 404
    assert ben.delete(f"/v1/conversations/{chat}").status_code == 404
    assert ben.post("/v1/ask", json=body).status_code == 404


def test_students_have_their_own_progress(students: Callable[[], TestClient]) -> None:
    ana, ben = join(students), join(students)
    question = ana.post("/v1/quiz", json={"subject": "cs", "count": 1}).json()["questions"][0]
    answer = {"question_id": question["id"], "answer": "0"}
    assert ana.post("/v1/quiz/answer", json=answer).status_code == 200
    assert ana.get("/v1/progress").json()["attempts"] == 1
    assert ben.get("/v1/progress").json()["attempts"] == 0


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/v1/documents"),
        ("PATCH", "/v1/documents/phenol.txt"),
        ("DELETE", "/v1/documents/phenol.txt"),
        ("POST", "/v1/ingest"),
        ("GET", "/v1/models"),
        ("POST", "/v1/models/download"),
        ("POST", "/v1/models/activate"),
        ("DELETE", "/v1/models/a.gguf"),
        ("POST", "/v1/run"),
        ("GET", "/v1/traces"),
    ],
)
def test_students_cannot_change_shared_things(
    students: Callable[[], TestClient], method: str, path: str
) -> None:
    assert join(students).request(method, path).status_code == 403


def test_students_can_read_the_shared_things(students: Callable[[], TestClient]) -> None:
    c = students()
    health = c.get("/v1/health").json()
    assert health["classroom"] is True
    assert health["code_runner"] is False
    assert health["index"]["docs_dir"] == ""  # a path on the teacher's computer
    assert c.get("/v1/documents").status_code == 200
    assert c.get("/v1/documents/phenol.txt/file").status_code == 200


@pytest.mark.parametrize("cookie", [None, "", "../../tutor", "A" * 32, "a" * 31])
def test_a_missing_or_forged_id_is_refused(
    students: Callable[[], TestClient], data_dir: Path, cookie: str | None
) -> None:
    c = students()
    headers = {} if cookie is None else {"Cookie": f"{COOKIE}={cookie}"}
    assert c.get("/v1/conversations", headers=headers).status_code == 401
    assert not (data_dir / "students").exists()


# --- The teacher ------------------------------------------------------------------
SKILL = "molar-mass"
NEW = {"title": "Week 1", "skill_ids": [SKILL], "goal": 2}


@pytest.fixture
def teacher(students: Callable[[], TestClient], settings: Settings) -> TestClient:
    c = join(students)
    code = teacher_code(settings).upper()  # as someone might type it
    assert c.post("/v1/teacher/login", json={"code": f" {code} "}).status_code == 204
    return c


def practise(c: TestClient, settings: Settings, right: int) -> None:
    """Answers this many different questions correctly, and one wrongly."""
    bank = QuestionBank.load(BUILTIN_PACKS_DIR, settings.packs_dir)
    body = {"skill_id": SKILL, "count": right + 1}
    questions = c.post("/v1/quiz", json=body).json()["questions"]
    for i, question in enumerate(questions):
        q = bank.get(question["id"])
        if isinstance(q, MultipleChoice):
            answer = q.options[q.answer] if i < right else q.options[q.answer - 1]
        else:
            assert isinstance(q, Numeric)
            answer = str(q.answer) if i < right else "-1"
        result = c.post("/v1/quiz/answer", json={"question_id": q.id, "answer": answer})
        assert result.json()["correct"] is (i < right)


def test_the_teachers_page_needs_the_code(
    students: Callable[[], TestClient], settings: Settings
) -> None:
    c = join(students)
    assert c.get("/v1/teacher/class").status_code == 401
    assert c.post("/v1/teacher/assignments", json=NEW).status_code == 401
    assert c.delete("/v1/teacher/assignments/x").status_code == 401
    assert c.post("/v1/teacher/login", json={"code": "aaaa-aaaa-aaaa"}).status_code == 403
    c.cookies.set(TEACHER_COOKIE, teacher_code(settings))  # the code itself isn't the cookie
    assert c.get("/v1/teacher/class").status_code == 401


def test_the_teacher_can_log_out_and_a_new_code_does_it_for_them(
    teacher: TestClient, settings: Settings
) -> None:
    assert teacher.get("/v1/teacher/class").status_code == 200
    old = teacher_code(settings)
    assert teacher_code(settings, new=True) != old
    assert teacher.get("/v1/teacher/class").status_code == 401
    teacher.post("/v1/teacher/login", json={"code": teacher_code(settings)})
    assert teacher.get("/v1/teacher/class").status_code == 200
    teacher.post("/v1/teacher/logout")
    assert teacher.get("/v1/teacher/class").status_code == 401


def test_students_see_their_own_progress_on_an_assignment(
    students: Callable[[], TestClient], teacher: TestClient, settings: Settings
) -> None:
    ana, ben = join(students), join(students)
    practise(ana, settings, 2)  # before it was assigned, so it doesn't count
    made = teacher.post("/v1/teacher/assignments", json={**NEW, "due": "2030-01-31"})
    assert made.status_code == 201
    (mine,) = ana.get("/v1/assignments").json()
    assert (mine["title"], mine["due"], mine["done"]) == ("Week 1", "2030-01-31", False)
    assert mine["skills"][0]["correct"] == 0

    practise(ana, settings, 3)
    (mine,) = ana.get("/v1/assignments").json()
    assert mine["done"] is True
    assert (mine["skills"][0]["correct"], mine["skills"][0]["goal"]) == (2, 2)
    assert ben.get("/v1/assignments").json()[0]["done"] is False

    path = f"/v1/teacher/assignments/{mine['id']}"
    assert teacher.delete(path).json()["assignments"] == []
    assert teacher.delete(path).status_code == 404
    assert ana.get("/v1/assignments").json() == []


def test_the_class_report_has_totals_but_not_for_a_few_students(
    students: Callable[[], TestClient], teacher: TestClient, settings: Settings
) -> None:
    def report() -> tuple[dict[str, Any], dict[str, Any]]:
        body = teacher.get("/v1/teacher/class").json()
        return body, next(s for s in body["skills"] if s["skill_id"] == SKILL)

    teacher.post("/v1/teacher/assignments", json=NEW)
    body, skill = report()
    assert (body["students"], skill["students"]) == (0, 0)

    for right in (1, 2):
        practise(join(students), settings, right)
    body, skill = report()
    assert body["students"] == 2
    assert body["answers"] is None
    assert body["assignments"][0]["finished"] is None
    assert {skill[k] for k in ("students", "mastered", "mastery", "accuracy")} == {None}

    practise(join(students), settings, 3)
    body, skill = report()
    assert (body["students"], body["answers"], skill["students"]) == (3, 9, 3)
    assert skill["accuracy"] == pytest.approx(6 / 9)
    assert body["assignments"][0]["finished"] == 2
    assert COOKIE not in str(body)


def test_students_who_stopped_coming_drop_out_of_the_report(tmp_path: Path) -> None:
    bank = QuestionBank.load(BUILTIN_PACKS_DIR)
    now = datetime(2030, 6, 1, tzinfo=timezone.utc)
    stores = []
    for days in (0, 5, 29, 31):
        store = LearningStore(tmp_path / f"{days}.db")
        learning = Learning(bank, store, clock=lambda d=days: now - timedelta(days=d))
        learning.answer(learning.quiz(skill_id=SKILL, count=1)[0].id, "0")
        stores.append(store)
    room = Classroom(
        bank, AssignmentStore(tmp_path / "class.db"), lambda: stores, clock=lambda: now
    )
    assert room.report().students == 3


@pytest.mark.parametrize(
    "change", [{"skill_ids": ["nope"]}, {"skill_ids": []}, {"goal": 0}, {"title": ""}]
)
def test_an_impossible_assignment_is_refused(
    teacher: TestClient, change: dict[str, object]
) -> None:
    assert teacher.post("/v1/teacher/assignments", json={**NEW, **change}).status_code == 422


def test_a_goal_never_asks_for_more_questions_than_there_are(tmp_path: Path) -> None:
    bank = QuestionBank.load(BUILTIN_PACKS_DIR)
    written = next(
        s for s in bank.skills if 0 < bank.question_count(s) < 20 and not bank.is_generated(s)
    )
    room = Classroom(bank, AssignmentStore(tmp_path / "class.db"), list)
    room.assign("All of it", [written, written], 20, None)
    (mine,) = room.assignments_for(LearningStore(tmp_path / "student.db"))
    assert [s.goal for s in mine.skills] == [bank.question_count(written)]


def test_outside_classroom_mode_there_is_no_teacher(make_app: MakeApp) -> None:
    with TestClient(make_app()) as c:
        for path in ("/v1/assignments", "/v1/teacher/class"):
            assert c.get(path).status_code == 404


def test_every_route_is_either_shared_own_or_refused_on_purpose(make_app: MakeApp) -> None:
    """A new route must be classified here, not discovered to be missing by a class."""
    teacher_only = {
        "POST /v1/documents",
        "PATCH /v1/documents/{name}",
        "DELETE /v1/documents/{name}",
        "POST /v1/ingest",
        "GET /v1/models",
        "POST /v1/models/download",
        "DELETE /v1/models/download",
        "POST /v1/models/activate",
        "DELETE /v1/models/{filename}",
        "POST /v1/run",
        "GET /v1/traces",
        "GET /v1/traces/{trace_id}",
    }
    paths = make_app().openapi()["paths"]
    calls = {f"{method.upper()} {path}" for path, methods in paths.items() for method in methods}
    assert len(calls) > 25
    allowed = (_SHARED, _OWN, _TEACHER)
    refused = {c for c in calls if not any(rule.fullmatch(c) for rule in allowed)}
    assert refused == teacher_only
