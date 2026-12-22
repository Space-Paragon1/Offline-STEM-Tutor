"""Saved conversations in a local SQLite database.

Uses only the standard library. Each operation opens its own short-lived
connection, so the store is safe to use from FastAPI's thread pool.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from stem_tutor.core.tutoring import TutoringState
from stem_tutor.core.types import Citation, Message, Mode, Role, Subject
from stem_tutor.storage.sqlite import connect, init_schema

DEFAULT_TITLE = "New chat"
TITLE_MAX_CHARS = 60

_SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    subject     TEXT NOT NULL,
    mode        TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id  TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role             TEXT NOT NULL,
    content          TEXT NOT NULL,
    route            TEXT,
    citations        TEXT NOT NULL DEFAULT '[]',
    latency_ms       REAL,
    created_at       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tutoring_state (
    conversation_id  TEXT PRIMARY KEY REFERENCES conversations(id) ON DELETE CASCADE,
    mode             TEXT NOT NULL,
    topic            TEXT NOT NULL,
    step             INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, id);
CREATE INDEX IF NOT EXISTS idx_conversations_updated ON conversations(updated_at DESC);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def make_title(question: str) -> str:
    """A short conversation title from the first question."""
    title = " ".join(question.split())
    if len(title) <= TITLE_MAX_CHARS:
        return title or DEFAULT_TITLE
    cut = title[:TITLE_MAX_CHARS].rsplit(" ", 1)[0]
    return cut + "…"


@dataclass(frozen=True)
class Conversation:
    id: str
    title: str
    subject: Subject
    mode: Mode
    created_at: str
    updated_at: str
    message_count: int = 0


@dataclass(frozen=True)
class StoredMessage:
    id: int
    role: Role
    content: str
    created_at: str
    route: str | None = None
    latency_ms: float | None = None
    citations: list[Citation] = field(default_factory=list)


class ConversationStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        init_schema(path, _SCHEMA)

    def _connect(self) -> AbstractContextManager[sqlite3.Connection]:
        return connect(self.path)

    # -- conversations ---------------------------------------------------------
    def create(
        self, subject: Subject = Subject.CS, mode: Mode = Mode.EXPLAIN, title: str = DEFAULT_TITLE
    ) -> Conversation:
        now = _now()
        conv = Conversation(uuid.uuid4().hex, title, subject, mode, now, now)
        with self._connect() as db:
            db.execute(
                "INSERT INTO conversations VALUES (?, ?, ?, ?, ?, ?)",
                (conv.id, conv.title, subject.value, mode.value, now, now),
            )
        return conv

    def recent(self, limit: int = 100) -> list[Conversation]:
        with self._connect() as db:
            rows = db.execute(
                """SELECT c.*, COUNT(m.id) AS message_count
                   FROM conversations c LEFT JOIN messages m ON m.conversation_id = c.id
                   GROUP BY c.id ORDER BY c.updated_at DESC, c.rowid DESC LIMIT ?""",
                (limit,),
            ).fetchall()
        return [self._conversation(r) for r in rows]

    def get(self, conversation_id: str) -> Conversation | None:
        with self._connect() as db:
            row = db.execute(
                """SELECT c.*, COUNT(m.id) AS message_count
                   FROM conversations c LEFT JOIN messages m ON m.conversation_id = c.id
                   WHERE c.id = ? GROUP BY c.id""",
                (conversation_id,),
            ).fetchone()
        return self._conversation(row) if row else None

    def update(
        self,
        conversation_id: str,
        *,
        title: str | None = None,
        subject: Subject | None = None,
        mode: Mode | None = None,
    ) -> Conversation | None:
        fields = {"title": title, "subject": subject and subject.value, "mode": mode and mode.value}
        changes = {k: v for k, v in fields.items() if v is not None}
        if changes:
            assignments = ", ".join(f"{k} = ?" for k in changes)
            with self._connect() as db:
                db.execute(
                    f"UPDATE conversations SET {assignments}, updated_at = ? WHERE id = ?",
                    (*changes.values(), _now(), conversation_id),
                )
        return self.get(conversation_id)

    def delete(self, conversation_id: str) -> bool:
        with self._connect() as db:
            cur = db.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
        return cur.rowcount > 0

    # -- messages --------------------------------------------------------------
    def messages(self, conversation_id: str) -> list[StoredMessage]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM messages WHERE conversation_id = ? ORDER BY id",
                (conversation_id,),
            ).fetchall()
        return [
            StoredMessage(
                id=r["id"],
                role=Role(r["role"]),
                content=r["content"],
                created_at=r["created_at"],
                route=r["route"],
                latency_ms=r["latency_ms"],
                citations=[Citation(**c) for c in json.loads(r["citations"])],
            )
            for r in rows
        ]

    def history(self, conversation_id: str, limit: int) -> list[Message]:
        """The last ``limit`` messages, oldest first, ready for the prompt."""
        if limit <= 0:
            return []
        with self._connect() as db:
            rows = db.execute(
                """SELECT role, content FROM messages WHERE conversation_id = ?
                   ORDER BY id DESC LIMIT ?""",
                (conversation_id, limit),
            ).fetchall()
        return [Message(Role(r["role"]), r["content"]) for r in reversed(rows)]

    def tutoring(self, conversation_id: str) -> TutoringState | None:
        """Which hint or Socratic round the conversation is on."""
        with self._connect() as db:
            row = db.execute(
                "SELECT mode, topic, step FROM tutoring_state WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
        return TutoringState(Mode(row["mode"]), row["topic"], row["step"]) if row else None

    def add_exchange(
        self,
        conversation_id: str,
        question: str,
        answer: str,
        route: str,
        citations: list[Citation],
        latency_ms: float,
        tutoring: TutoringState | None = None,
    ) -> None:
        """Save a question, its answer and the tutoring step it was answered on.

        The first question becomes the conversation's title.
        """
        now = _now()
        with self._connect() as db:
            db.execute(
                """INSERT INTO messages (conversation_id, role, content, created_at)
                   VALUES (?, 'user', ?, ?)""",
                (conversation_id, question, now),
            )
            db.execute(
                """INSERT INTO messages
                   (conversation_id, role, content, route, citations, latency_ms, created_at)
                   VALUES (?, 'assistant', ?, ?, ?, ?, ?)""",
                (
                    conversation_id,
                    answer,
                    route,
                    json.dumps([asdict(c) for c in citations]),
                    latency_ms,
                    now,
                ),
            )
            db.execute("DELETE FROM tutoring_state WHERE conversation_id = ?", (conversation_id,))
            if tutoring is not None:
                db.execute(
                    "INSERT INTO tutoring_state VALUES (?, ?, ?, ?)",
                    (conversation_id, tutoring.mode.value, tutoring.topic, tutoring.step),
                )
            db.execute(
                """UPDATE conversations
                   SET updated_at = ?,
                       title = CASE WHEN title = ? THEN ? ELSE title END
                   WHERE id = ?""",
                (now, DEFAULT_TITLE, make_title(question), conversation_id),
            )

    # -- export ----------------------------------------------------------------
    def export_markdown(self, conversation_id: str) -> str | None:
        conv = self.get(conversation_id)
        if conv is None:
            return None
        lines = [
            f"# {conv.title}",
            "",
            f"*Subject: {conv.subject.value} · Mode: {conv.mode.value} · "
            f"Started: {conv.created_at[:16].replace('T', ' ')} UTC*",
        ]
        for m in self.messages(conversation_id):
            speaker = "Student" if m.role is Role.USER else "Tutor"
            lines += ["", f"## {speaker}", "", m.content]
            if m.citations:
                lines += ["", "**Sources:**"]
                for c in m.citations:
                    page = f", p. {c.page}" if c.page else ""
                    lines.append(f"- {c.source}{page}")
        return "\n".join(lines) + "\n"

    @staticmethod
    def _conversation(row: sqlite3.Row) -> Conversation:
        return Conversation(
            id=row["id"],
            title=row["title"],
            subject=Subject(row["subject"]),
            mode=Mode(row["mode"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            message_count=row["message_count"],
        )
