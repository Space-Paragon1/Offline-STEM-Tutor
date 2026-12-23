"""What the teacher has assigned to the class, in SQLite."""

from __future__ import annotations

import json
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from stem_tutor.storage.sqlite import connect, init_schema

_SCHEMA = """
CREATE TABLE IF NOT EXISTS assignments (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    skill_ids   TEXT NOT NULL,
    goal        INTEGER NOT NULL,
    due         TEXT,
    created_at  TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class Assignment:
    id: str
    title: str
    skill_ids: tuple[str, ...]
    goal: int  # different questions to get right in each skill
    due: date | None
    created_at: datetime


class AssignmentStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        init_schema(path, _SCHEMA)

    def add(
        self, title: str, skill_ids: list[str], goal: int, due: date | None, at: datetime
    ) -> Assignment:
        new = Assignment(secrets.token_hex(8), title, tuple(skill_ids), goal, due, at)
        with connect(self.path) as db:
            db.execute(
                "INSERT INTO assignments (id, title, skill_ids, goal, due, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (
                    new.id, title, json.dumps(skill_ids), goal,
                    due.isoformat() if due else None, at.isoformat(),
                ),
            )  # fmt: skip
        return new

    def all(self) -> list[Assignment]:
        """Newest first."""
        with connect(self.path) as db:
            rows = db.execute("SELECT * FROM assignments ORDER BY created_at DESC").fetchall()
        return [self._assignment(r) for r in rows]

    def remove(self, assignment_id: str) -> bool:
        with connect(self.path) as db:
            done = db.execute("DELETE FROM assignments WHERE id = ?", (assignment_id,))
        return done.rowcount > 0

    @staticmethod
    def _assignment(row: sqlite3.Row) -> Assignment:
        return Assignment(
            id=row["id"],
            title=row["title"],
            skill_ids=tuple(json.loads(row["skill_ids"])),
            goal=row["goal"],
            due=date.fromisoformat(row["due"]) if row["due"] else None,
            created_at=datetime.fromisoformat(row["created_at"]),
        )
