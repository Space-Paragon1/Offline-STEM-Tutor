from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from stem_tutor.core.types import Citation, Mode, Role, Subject
from stem_tutor.llm.fake import FakeProvider
from stem_tutor.storage.conversations import DEFAULT_TITLE, ConversationStore, make_title


@pytest.fixture
def store(tmp_path: Path) -> ConversationStore:
    return ConversationStore(tmp_path / "db" / "tutor.db")


CITE = Citation("a.pdf", 2, "a.pdf::p2::c0", "snippet", 0.03)


class TestStore:
    def test_create_and_get(self, store: ConversationStore) -> None:
        conv = store.create(Subject.CHEM, Mode.QUIZ)
        got = store.get(conv.id)
        assert got is not None
        assert (got.title, got.subject, got.mode, got.message_count) == (
            DEFAULT_TITLE, Subject.CHEM, Mode.QUIZ, 0,
        )  # fmt: skip

    def test_exchange_round_trip(self, store: ConversationStore) -> None:
        conv = store.create()
        store.add_exchange(conv.id, "What is a heap?", "A tree…", "llm", [CITE], 120.5)
        msgs = store.messages(conv.id)
        assert [m.role for m in msgs] == [Role.USER, Role.ASSISTANT]
        assert msgs[1].citations == [CITE]
        assert msgs[1].route == "llm"
        assert msgs[1].latency_ms == 120.5

    def test_first_question_becomes_title_once(self, store: ConversationStore) -> None:
        conv = store.create()
        store.add_exchange(conv.id, "What is a heap?", "…", "llm", [], 1)
        store.add_exchange(conv.id, "And a stack?", "…", "llm", [], 1)
        assert store.get(conv.id).title == "What is a heap?"  # type: ignore[union-attr]

    def test_custom_title_is_kept(self, store: ConversationStore) -> None:
        conv = store.create(title="Exam prep")
        store.add_exchange(conv.id, "q", "a", "llm", [], 1)
        assert store.get(conv.id).title == "Exam prep"  # type: ignore[union-attr]

    def test_history_is_most_recent_oldest_first(self, store: ConversationStore) -> None:
        conv = store.create()
        for i in range(3):
            store.add_exchange(conv.id, f"q{i}", f"a{i}", "llm", [], 1)
        history = store.history(conv.id, limit=3)
        assert [m.content for m in history] == ["a1", "q2", "a2"]
        assert store.history(conv.id, limit=0) == []

    def test_recent_orders_by_activity(self, store: ConversationStore) -> None:
        a, b = store.create(), store.create()
        store.add_exchange(a.id, "q", "a", "llm", [], 1)
        assert [c.id for c in store.recent()][:2] == [a.id, b.id]

    def test_update_and_delete_cascade(self, store: ConversationStore) -> None:
        conv = store.create()
        store.add_exchange(conv.id, "q", "a", "llm", [], 1)
        updated = store.update(conv.id, title="Renamed", mode=Mode.HINTS)
        assert updated is not None
        assert (updated.title, updated.mode) == ("Renamed", Mode.HINTS)
        assert store.delete(conv.id)
        assert store.get(conv.id) is None
        assert store.messages(conv.id) == []
        assert not store.delete(conv.id)

    def test_export_markdown(self, store: ConversationStore) -> None:
        conv = store.create(Subject.CHEM)
        store.add_exchange(conv.id, "Why is phenol acidic?", "Resonance.", "llm", [CITE], 1)
        md = store.export_markdown(conv.id)
        assert md is not None
        assert md.startswith("# Why is phenol acidic?")
        assert "## Student\n\nWhy is phenol acidic?" in md
        assert "## Tutor\n\nResonance." in md
        assert "- a.pdf, p. 2" in md
        assert store.export_markdown("missing") is None

    @pytest.mark.parametrize(
        ("question", "expected"),
        [
            ("  What   is a heap? ", "What is a heap?"),
            ("", DEFAULT_TITLE),
            ("word " * 30, ("word " * 12).strip() + "…"),
        ],
    )
    def test_make_title(self, question: str, expected: str) -> None:
        assert make_title(question) == expected


class TestConversationAPI:
    def test_crud(self, client: TestClient) -> None:
        created = client.post("/v1/conversations", json={"subject": "chem", "mode": "hints"})
        assert created.status_code == 201
        cid = created.json()["id"]

        assert [c["id"] for c in client.get("/v1/conversations").json()] == [cid]

        renamed = client.patch(f"/v1/conversations/{cid}", json={"title": "Acids"})
        assert renamed.json()["title"] == "Acids"

        assert client.delete(f"/v1/conversations/{cid}").status_code == 204
        assert client.get(f"/v1/conversations/{cid}").status_code == 404
        assert client.delete(f"/v1/conversations/{cid}").status_code == 404

    def test_ask_uses_stored_history(self, client: TestClient, fake_llm: FakeProvider) -> None:
        cid = client.post("/v1/conversations", json={}).json()["id"]
        client.post("/v1/ask", json={"question": "What is recursion?", "conversation_id": cid})
        client.post(
            "/v1/ask",
            json={
                "question": "Give an example",
                "conversation_id": cid,
                # Ignored: with a conversation, history comes from storage.
                "history": [{"role": "user", "content": "IGNORED"}],
            },
        )
        prompt = fake_llm.prompts[-1]
        assert "Student: What is recursion?" in prompt
        assert "IGNORED" not in prompt

        detail = client.get(f"/v1/conversations/{cid}").json()
        assert detail["message_count"] == 4
        assert detail["title"] == "What is recursion?"

    def test_ask_updates_subject_and_mode(self, client: TestClient) -> None:
        cid = client.post("/v1/conversations", json={}).json()["id"]
        client.post(
            "/v1/ask",
            json={
                "question": "molar mass of H2O",
                "subject": "chem",
                "mode": "quiz",
                "conversation_id": cid,
            },
        )
        conv = client.get(f"/v1/conversations/{cid}").json()
        assert (conv["subject"], conv["mode"]) == ("chem", "quiz")
        assert conv["messages"][1]["route"] == "tool:molar_mass"

    def test_export(self, client: TestClient) -> None:
        cid = client.post("/v1/conversations", json={}).json()["id"]
        client.post("/v1/ask", json={"question": "What is a stack?", "conversation_id": cid})
        r = client.get(f"/v1/conversations/{cid}/export")
        assert r.headers["content-type"].startswith("text/markdown")
        assert 'filename="What is a stack_.md"' in r.headers["content-disposition"]
        assert "## Tutor" in r.text

    def test_unknown_conversation(self, client: TestClient) -> None:
        r = client.post("/v1/ask", json={"question": "hi", "conversation_id": "missing"})
        assert r.status_code == 404
