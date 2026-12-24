"""Per-skill learning state and the log of quiz attempts, in SQLite."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from stem_tutor.learning.fsrs import Card
from stem_tutor.learning.models import QUESTION_ADAPTER, Question
from stem_tutor.storage.sqlite import connect, init_schema

_SCHEMA = """
CREATE TABLE IF NOT EXISTS skill_state (
    skill_id     TEXT PRIMARY KEY,
    p_known      REAL NOT NULL,
    attempts     INTEGER NOT NULL DEFAULT 0,
    correct      INTEGER NOT NULL DEFAULT 0,
    stability    REAL NOT NULL DEFAULT 0,
    difficulty   REAL NOT NULL DEFAULT 0,
    reps         INTEGER NOT NULL DEFAULT 0,
    lapses       INTEGER NOT NULL DEFAULT 0,
    last_review  TEXT,
    due          TEXT,
    updated_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attempts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    skill_id     TEXT NOT NULL,
    question_id  TEXT NOT NULL,
    correct      INTEGER NOT NULL,
    score        REAL NOT NULL,
    answer       TEXT NOT NULL,
    created_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS written_questions (
    seq       INTEGER PRIMARY KEY AUTOINCREMENT,
    id        TEXT NOT NULL UNIQUE,
    question  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attempts_created ON attempts(created_at);
"""


@dataclass(frozen=True)
class SkillState:
    skill_id: str
    p_known: float
    attempts: int
    correct: int
    card: Card


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _dt(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text) if text else None


class LearningStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        init_schema(path, _SCHEMA)

    def _connect(self) -> AbstractContextManager[sqlite3.Connection]:
        return connect(self.path)

    def get(self, skill_id: str) -> SkillState | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM skill_state WHERE skill_id = ?", (skill_id,)).fetchone()
        return self._state(row) if row else None

    def all(self) -> dict[str, SkillState]:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM skill_state").fetchall()
        return {r["skill_id"]: self._state(r) for r in rows}

    def record(
        self,
        state: SkillState,
        question_id: str,
        correct: bool,
        score: float,
        answer: str,
        at: datetime,
    ) -> None:
        """Save one attempt and the skill's new state in a single transaction."""
        c = state.card
        with self._connect() as db:
            db.execute(
                "INSERT INTO attempts (skill_id, question_id, correct, score, answer, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (state.skill_id, question_id, int(correct), score, answer, at.isoformat()),
            )
            db.execute(
                """
                INSERT INTO skill_state (skill_id, p_known, attempts, correct, stability,
                    difficulty, reps, lapses, last_review, due, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(skill_id) DO UPDATE SET
                    p_known = excluded.p_known, attempts = excluded.attempts,
                    correct = excluded.correct, stability = excluded.stability,
                    difficulty = excluded.difficulty, reps = excluded.reps,
                    lapses = excluded.lapses, last_review = excluded.last_review,
                    due = excluded.due, updated_at = excluded.updated_at
                """,
                (
                    state.skill_id, state.p_known, state.attempts, state.correct,
                    c.stability, c.difficulty, c.reps, c.lapses,
                    _iso(c.last_review), _iso(c.due), at.isoformat(),
                ),
            )  # fmt: skip

    def save_written(self, questions: Iterable[Question], keep: int = 200) -> None:
        """Keep model-written questions so they can be graded later; old ones are dropped."""
        with self._connect() as db:
            db.executemany(
                "INSERT INTO written_questions (id, question) VALUES (?, ?)",
                [(q.id, q.model_dump_json()) for q in questions],
            )
            db.execute(
                "DELETE FROM written_questions WHERE seq <= "
                "(SELECT MAX(seq) FROM written_questions) - ?",
                (keep,),
            )

    def written(self, question_id: str) -> Question | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT question FROM written_questions WHERE id = ?", (question_id,)
            ).fetchone()
        return QUESTION_ADAPTER.validate_json(row["question"]) if row else None

    def practice_days(self) -> set[date]:
        """Local calendar days with at least one attempt (for streaks)."""
        with self._connect() as db:
            rows = db.execute("SELECT created_at FROM attempts").fetchall()
        return {datetime.fromisoformat(r["created_at"]).astimezone().date() for r in rows}

    def totals(self) -> tuple[int, int]:
        """``(attempts, correct)`` across all skills."""
        with self._connect() as db:
            row = db.execute(
                "SELECT COUNT(*) AS n, COALESCE(SUM(correct), 0) AS ok FROM attempts"
            ).fetchone()
        return int(row["n"]), int(row["ok"])

    def last_attempt(self) -> datetime | None:
        with self._connect() as db:
            row = db.execute("SELECT MAX(created_at) AS at FROM attempts").fetchone()
        return _dt(row["at"])

    def solved_since(self, since: datetime) -> dict[str, int]:
        """Different questions answered correctly since then, per skill."""
        with self._connect() as db:
            rows = db.execute(
                "SELECT skill_id, COUNT(DISTINCT question_id) AS n FROM attempts"
                " WHERE correct = 1 AND created_at >= ? GROUP BY skill_id",
                (since.isoformat(),),
            ).fetchall()
        return {r["skill_id"]: int(r["n"]) for r in rows}

    def reset(self) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM attempts")
            db.execute("DELETE FROM skill_state")

    @staticmethod
    def _state(row: sqlite3.Row) -> SkillState:
        return SkillState(
            skill_id=row["skill_id"],
            p_known=row["p_known"],
            attempts=row["attempts"],
            correct=row["correct"],
            card=Card(
                stability=row["stability"],
                difficulty=row["difficulty"],
                reps=row["reps"],
                lapses=row["lapses"],
                last_review=_dt(row["last_review"]),
                due=_dt(row["due"]),
            ),
        )
