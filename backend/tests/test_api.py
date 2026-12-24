from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from stem_tutor.config import Settings
from stem_tutor.core.tutor import Tutor
from stem_tutor.core.types import Mode, Subject
from stem_tutor.evals.cases import load_cases
from stem_tutor.llm.fake import FakeProvider
from stem_tutor.llm.llama_cpp import LlamaCppProvider
from stem_tutor.rag.hybrid import HybridRetriever
from stem_tutor.tools.base import default_registry
from stem_tutor.tools.structures import rdkit_available


def test_health(client: TestClient) -> None:
    body = client.get("/v1/health").json()
    assert body["ok"] is True
    assert body["llm"] == {"provider": "fake", "ready": True, "error": None, "model": "fake"}
    assert body["index"]["chunks"] > 0
    assert body["index"]["documents"] == 3
    assert body["index"]["vectors"] is True
    assert body["tools"] == 15 + rdkit_available()


def test_tools_listing(client: TestClient) -> None:
    tools = {t["name"]: t for t in client.get("/v1/tools").json()}
    assert tools["molar_mass"]["subjects"] == ["chem"]
    assert tools["complexity"]["subjects"] == ["cs"]
    schema = tools["molar_mass"]["input_schema"]
    assert schema["required"] == ["formula"]
    assert schema["properties"]["formula"]["type"] == "string"


def test_call_tool(client: TestClient) -> None:
    body = {"arguments": {"equation": "H2 + O2 -> H2O"}}
    r = client.post("/v1/tools/balance_equation/call", json=body)
    assert r.status_code == 200
    body = r.json()
    assert body["tool"] == "balance_equation"
    assert body["data"]["balanced"] == "2 H2 + O2 → 2 H2O"


def test_call_tool_errors(client: TestClient) -> None:
    assert client.post("/v1/tools/nope/call", json={}).status_code == 404
    r = client.post("/v1/tools/ideal_gas/call", json={"arguments": {"volume": 1}})
    assert r.status_code == 422
    assert "exactly three" in r.json()["detail"]["message"]
    r = client.post("/v1/tools/balance_equation/call", json={"arguments": {"equation": "Na -> Cl"}})
    assert r.status_code == 422
    assert "can't be balanced" in r.json()["detail"]["message"]


def test_tool_route(client: TestClient, fake_llm: FakeProvider) -> None:
    r = client.post("/v1/ask", json={"question": "molar mass of H2O", "subject": "chem"})
    body = r.json()
    assert r.status_code == 200
    assert body["route"] == "tool:molar_mass"
    assert "18.015 g/mol" in body["answer"]
    assert fake_llm.prompts == []  # the LLM was never called


def test_llm_route_with_citations(client: TestClient, fake_llm: FakeProvider) -> None:
    r = client.post(
        "/v1/ask",
        json={
            "question": "Why is phenol acidic?",
            "subject": "chem",
            "mode": "socratic",
            "history": [
                {"role": "user", "content": "What is benzene?"},
                {"role": "assistant", "content": "An aromatic ring."},
            ],
        },
    )
    body = r.json()
    assert body["route"] == "socratic:1/4"
    assert body["answer"] == "[fake model] You asked: Why is phenol acidic?"
    assert body["citations"][0]["source"] == "phenol.txt"
    assert body["latency_ms"] >= 0

    prompt = fake_llm.prompts[-1]
    assert "Mode: SOCRATIC" in prompt
    assert "Student: What is benzene?" in prompt
    assert "phenoxide" in prompt  # retrieved context reached the prompt


def test_validation_errors(client: TestClient) -> None:
    assert client.post("/v1/ask", json={"question": ""}).status_code == 422
    assert client.post("/v1/ask", json={"question": "q", "subject": "bio"}).status_code == 422
    assert client.post("/v1/ask", json={"question": "q", "mode": "lecture"}).status_code == 422
    bad_history = {"question": "q", "history": [{"role": "system", "content": "x"}]}
    assert client.post("/v1/ask", json=bad_history).status_code == 422


def test_ingest_picks_up_new_documents(client: TestClient, settings: Settings) -> None:
    before = client.get("/v1/health").json()["index"]["chunks"]
    (settings.docs_dir / "stacks.md").write_text(
        "A stack is a last-in, first-out data structure with push and pop operations."
    )
    body = client.post("/v1/ingest").json()
    assert body["ok"] is True
    assert body["chunks"] == before + 1

    r = client.post("/v1/ask", json={"question": "how does a stack push and pop?"})
    assert r.json()["citations"][0]["source"] == "stacks.md"


def test_missing_model_degrades_gracefully(settings: Settings, tmp_path: Path) -> None:
    llm = LlamaCppProvider(model_path=tmp_path / "missing.gguf")
    retriever = HybridRetriever(settings.index_dir)
    tutor = Tutor(settings, llm, retriever, default_registry(load_plugins=False))

    # Tools still work without a model...
    assert tutor.ask("molar mass of NaCl", subject=Subject.CHEM).route.startswith("tool:")
    # ...and LLM questions explain what's wrong instead of crashing.
    answer = tutor.ask("explain recursion")
    assert answer.route == "error"
    assert "download a model under **Models**" in answer.answer
    assert str(tmp_path) not in answer.answer  # a file path helps no student
    assert llm.error is not None

    # A question for another subject's tool is sent there.
    answer = tutor.ask("Balance C3H8 + O2 -> CO2 + H2O", subject=Subject.CS)
    assert answer.suggested_subject is Subject.CHEM
    assert "Switch to **Chemistry**" in answer.answer

    # Students can't download a model in a classroom.
    shared = settings.model_copy(update={"classroom": True})
    tutor = Tutor(shared, llm, retriever, default_registry(load_plugins=False))
    answer = tutor.ask("explain recursion")
    assert "tell your teacher" in answer.answer
    assert "**Models**" not in answer.answer


def test_a_model_that_fails_to_load_says_why(settings: Settings) -> None:
    class Broken(FakeProvider):
        is_ready = False
        error = "Failed to load model: not enough memory"

    tutor = Tutor(settings, Broken(), HybridRetriever(settings.index_dir), default_registry())
    assert "not enough memory" in tutor.ask("explain recursion").answer


def test_suggests_the_subject_whose_tool_can_answer(settings: Settings) -> None:
    tutor = Tutor(
        settings,
        FakeProvider(),
        HybridRetriever(settings.index_dir),
        default_registry(load_plugins=False),
    )
    answer = tutor.ask("Solve x^2 - 5x + 6 = 0", subject=Subject.CS)
    assert answer.route == "llm"  # the model still answers
    assert answer.suggested_subject is Subject.MATH

    for question, subject, mode in [
        ("Solve x^2 - 5x + 6 = 0", Subject.MATH, Mode.EXPLAIN),  # already there
        ("Solve x^2 - 5x + 6 = 0", Subject.CS, Mode.QUIZ),
        ("Balance a binary search tree", Subject.CS, Mode.EXPLAIN),
        ("Why do we balance equations?", Subject.CS, Mode.EXPLAIN),
    ]:
        assert tutor.ask(question, subject, mode).suggested_subject is None


def test_the_right_subject_for_every_golden_question(settings: Settings) -> None:
    tutor = Tutor(
        settings,
        FakeProvider(),
        HybridRetriever(settings.index_dir),
        default_registry(load_plugins=False),
    )
    for case in load_cases().routing:
        for subject in set(Subject) - {case.subject}:
            found = tutor.other_subject(case.question, subject)
            if case.tool is None:
                assert found is None, case.question
            elif not case.needs_model and not tutor.tools.find(case.question, subject):
                assert found is case.subject, case.question


def test_empty_question_after_strip(settings: Settings) -> None:
    tutor = Tutor(
        settings,
        FakeProvider(),
        HybridRetriever(settings.index_dir),
        default_registry(load_plugins=False),
    )
    assert tutor.ask("   ").route == "error"
