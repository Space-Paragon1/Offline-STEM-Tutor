from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from stem_tutor.api.app import create_app
from stem_tutor.config import Settings
from stem_tutor.llm.fake import FakeProvider
from stem_tutor.rag.hybrid import HybridRetriever


def test_packs(client: TestClient) -> None:
    packs = {p["id"]: p for p in client.get("/v1/packs").json()}
    assert packs["intro-chemistry"]["version"] == "1.0.0"
    assert packs["intro-cs"]["skills"] == 5
    assert packs["intro-cs"]["questions"] > 0


def test_skills_filter_by_subject(client: TestClient) -> None:
    skills = client.get("/v1/skills", params={"subject": "chem"}).json()
    assert {s["subject"] for s in skills} == {"chem"}
    molar = next(s for s in skills if s["id"] == "molar-mass")
    assert molar["generated"] is True
    assert molar["pack"] == "intro-chemistry"


def test_quiz_never_leaks_answers(client: TestClient) -> None:
    res = client.post("/v1/quiz", json={"subject": "cs", "count": 8})
    assert res.status_code == 200
    questions = res.json()["questions"]
    assert len(questions) == 8
    text = json.dumps(questions)
    for forbidden in ('"answer"', "explanation", "rubric", "sample_answer"):
        assert forbidden not in text
    choice = next(q for q in questions if q["kind"] == "multiple_choice")
    assert len(choice["options"]) >= 2


def test_quiz_for_one_skill(client: TestClient) -> None:
    res = client.post("/v1/quiz", json={"skill_id": "molarity", "count": 3})
    questions = res.json()["questions"]
    assert {q["skill_id"] for q in questions} == {"molarity"}
    numeric = next(q for q in questions if q["kind"] == "numeric")
    assert numeric["unit"] in {"mol/L", "mol"}


def test_quiz_validation(client: TestClient) -> None:
    assert client.post("/v1/quiz", json={"skill_id": "alchemy"}).status_code == 404
    assert client.post("/v1/quiz", json={"count": 0}).status_code == 422
    assert client.post("/v1/quiz", json={"count": 21}).status_code == 422


def test_answer_then_progress(client: TestClient) -> None:
    res = client.post("/v1/quiz/answer", json={"question_id": "cs-lifo", "answer": "Stack"})
    assert res.status_code == 200
    body = res.json()
    assert body["correct"] is True
    assert body["expected"] == "Stack"
    assert body["explanation"]
    assert body["skill"]["mastery"] > body["mastery_before"]
    assert body["skill"]["due"] is not None

    wrong = client.post(
        "/v1/quiz/answer", json={"question_id": "gen:molar-mass:H2O", "answer": "20 g/mol"}
    ).json()
    assert wrong["correct"] is False
    assert wrong["expected"] == "18.02 g/mol"
    assert "18.015" in wrong["explanation"]

    progress = client.get("/v1/progress").json()
    assert progress["attempts"] == 2
    assert progress["correct"] == 1
    assert progress["accuracy"] == 0.5
    assert progress["streak_days"] == 1
    by_id = {s["skill_id"]: s for s in progress["skills"]}
    assert by_id["data-structures"]["status"] == "learning"
    assert by_id["recursion"]["status"] == "new"
    assert progress["suggestion"]["skill_id"] == "molar-mass"

    cs_only = client.get("/v1/progress", params={"subject": "cs"}).json()
    assert cs_only["attempts"] == 1


def test_unknown_question(client: TestClient) -> None:
    res = client.post("/v1/quiz/answer", json={"question_id": "nope", "answer": "1"})
    assert res.status_code == 404


def test_reset_progress(client: TestClient) -> None:
    client.post("/v1/quiz/answer", json={"question_id": "cs-lifo", "answer": "Stack"})
    assert client.delete("/v1/progress").status_code == 204
    assert client.get("/v1/progress").json()["attempts"] == 0


def test_progress_survives_a_restart(
    settings: Settings, retriever: HybridRetriever, fake_llm: FakeProvider
) -> None:
    app = create_app(settings, llm=fake_llm, retriever=retriever, preload_model=False)
    with TestClient(app) as c:
        c.post("/v1/quiz/answer", json={"question_id": "cs-lifo", "answer": "Stack"})
    app = create_app(settings, llm=fake_llm, retriever=retriever, preload_model=False)
    with TestClient(app) as c:
        assert c.get("/v1/progress").json()["attempts"] == 1


def test_user_pack_from_data_dir(
    settings: Settings, retriever: HybridRetriever, fake_llm: FakeProvider, data_dir: Path
) -> None:
    packs = data_dir / "packs"
    packs.mkdir()
    (packs / "physics.json").write_text(
        json.dumps({
            "id": "physics", "name": "Physics", "version": "0.1.0",
            "skills": [{"id": "kinematics", "name": "Kinematics", "subject": "cs"}],
            "questions": [{"kind": "numeric", "id": "phys-v", "skill": "kinematics",
                           "prompt": "A car covers 100 m in 20 s. Speed in m/s?", "answer": 5}],
        })
    )  # fmt: skip
    app = create_app(settings, llm=fake_llm, retriever=retriever, preload_model=False)
    with TestClient(app) as c:
        assert "physics" in {p["id"] for p in c.get("/v1/packs").json()}
        q = c.post("/v1/quiz", json={"skill_id": "kinematics"}).json()["questions"]
        assert q[0]["id"] == "phys-v"
        assert c.post("/v1/quiz/answer", json={"question_id": "phys-v", "answer": "5"}).json()[
            "correct"
        ]
