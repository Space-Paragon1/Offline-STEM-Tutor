"""The served web app, and classroom mode: students kept apart, shared things locked."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from stem_tutor.api.app import create_app
from stem_tutor.api.classroom import _OWN, _SHARED, COOKIE
from stem_tutor.config import Settings
from stem_tutor.llm.fake import FakeProvider
from stem_tutor.rag.hybrid import HybridRetriever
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
    refused = {c for c in calls if not _SHARED.fullmatch(c) and not _OWN.fullmatch(c)}
    assert refused == teacher_only
