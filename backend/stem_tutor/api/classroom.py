"""Classroom mode: one server, many students on the same network.

There are no student accounts. Each browser gets a random id in a cookie, and its chats and
progress live in a database of their own. Everything that would affect the whole class
(documents, models, the code runner, other people's questions) is off over HTTP: the
teacher manages those with the ``stem-tutor`` command on the server.

The teacher's own page needs a code, which only someone at the server can read
(``stem-tutor teacher-code``). It shows totals for the class; see learning/classroom.py.

This separates students from each other. It isn't a login: whoever uses a browser
profile sees what it saved, and anyone on the network can open the site.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
from collections.abc import Iterator
from dataclasses import replace
from functools import lru_cache
from http.cookies import CookieError, SimpleCookie
from pathlib import Path

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from stem_tutor.api.deps import Services
from stem_tutor.config import Settings
from stem_tutor.learning import Learning, QuestionBank
from stem_tutor.learning.classroom import Classroom
from stem_tutor.storage.assignments import AssignmentStore
from stem_tutor.storage.conversations import ConversationStore
from stem_tutor.storage.learning import LearningStore

COOKIE = "stem_tutor_student"
TEACHER_COOKIE = "stem_tutor_teacher"
TEACHER_HOURS = 12
_COOKIE_DAYS = 365
_ID_RE = re.compile(r"[0-9a-f]{32}")  # also what makes it safe as a file name

# Anything not listed is refused, so a route added later is closed until someone decides.
_SHARED = re.compile(  # the same for everyone; needs no student
    r"GET /v1/(health|tools|packs|structures\.svg|documents|documents/progress"
    r"|documents/[^/]+/file)"
    r"|POST /v1/tools/[^/]+/call"
    r"|POST /v1/teacher/(login|logout)"
)
_OWN = re.compile(  # reads or changes only the student's own data
    r"(GET|POST) /v1/conversations"
    r"|(GET|PATCH|DELETE) /v1/conversations/[^/]+"
    r"|GET /v1/conversations/[^/]+/export"
    r"|POST /v1/(ask|ask/stream|quiz|quiz/write|quiz/answer)"
    r"|GET /v1/(skills|progress|assignments)"
    r"|DELETE /v1/progress"
)
_TEACHER = re.compile(  # needs the teacher's code
    r"GET /v1/teacher/class"
    r"|POST /v1/teacher/assignments"
    r"|DELETE /v1/teacher/assignments/[^/]+"
)


def classroom_settings(settings: Settings) -> Settings:
    """Traces hold everyone's questions, and the code runner isn't a security boundary."""
    return settings.model_copy(update={"enable_tracing": False, "enable_code_runner": False})


def teacher_code(settings: Settings, *, new: bool = False) -> str:
    """The code for the teacher's page, made at random the first time it is needed."""
    path = settings.data_dir / "classroom" / "teacher-code"
    if not new and path.is_file() and (code := path.read_text("utf-8").strip()):
        return code
    # 60 random bits, so it can't be guessed. Base32 has no 0, 1 or 8 to misread.
    text = base64.b32encode(secrets.token_bytes(15)).decode().lower()[:12]
    code = "-".join((text[:4], text[4:8], text[8:]))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600)
    path.write_text(code + "\n", "utf-8")
    return code


def teacher_token(code: str) -> str:
    """What the cookie holds: proof of the code, but not the code. A new code ends it."""
    return hmac.new(code.encode(), b"stem-tutor teacher", hashlib.sha256).hexdigest()


def _cookie(headers: Headers, name: str) -> str:
    try:
        cookie = SimpleCookie(headers.get("cookie", "")).get(name)
    except CookieError:
        return ""
    return cookie.value if cookie else ""


def _student_id(headers: Headers) -> str | None:
    value = _cookie(headers, COOKIE)
    return value if _ID_RE.fullmatch(value) else None


class ClassroomMiddleware:
    """Hands out student ids with the page, and refuses what students may not do."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    def _is_teacher(self, headers: Headers) -> bool:
        token = teacher_token(teacher_code(self.settings))
        return hmac.compare_digest(_cookie(headers, TEACHER_COOKIE).encode(), token.encode())

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        student = _student_id(headers)
        path: str = scope["path"]
        if path.startswith("/v1"):
            call = f"{scope['method']} {path}"
            if _OWN.fullmatch(call):
                if student is None:
                    refusal = JSONResponse(
                        {"detail": "Open the tutor's page first, with cookies allowed."}, 401
                    )
                    await refusal(scope, receive, send)
                    return
                scope.setdefault("state", {})["student"] = student
            elif _TEACHER.fullmatch(call):
                if not self._is_teacher(headers):
                    refusal = JSONResponse({"detail": "Enter the teacher code first."}, 401)
                    await refusal(scope, receive, send)
                    return
            elif not _SHARED.fullmatch(call):
                refusal = JSONResponse(
                    {"detail": "In classroom mode, only the teacher can do this."}, 403
                )
                await refusal(scope, receive, send)
                return
            await self.app(scope, receive, send)
            return

        # A page load. The cookie is set here and not by the API, because the page makes
        # several API calls at once and each would be given a different id.
        async def send_with_cookie(message: Message) -> None:
            if student is None and message["type"] == "http.response.start":
                MutableHeaders(scope=message).append(
                    "set-cookie",
                    f"{COOKIE}={secrets.token_hex(16)}; Path=/; Max-Age={_COOKIE_DAYS * 86400}; "
                    "HttpOnly; SameSite=Strict",
                )
            await send(message)

        await self.app(scope, receive, send_with_cookie)


def _students_dir(settings: Settings) -> Path:
    return settings.data_dir / "students"


def build_classroom(settings: Settings, bank: QuestionBank) -> Classroom:
    def students() -> Iterator[LearningStore]:
        for path in _students_dir(settings).glob("*.db"):
            if _ID_RE.fullmatch(path.stem):
                yield LearningStore(path)

    store = AssignmentStore(settings.data_dir / "classroom" / "classroom.db")
    return Classroom(bank, store, students)


@lru_cache(maxsize=256)
def _stores(path: Path) -> tuple[ConversationStore, LearningStore]:
    return ConversationStore(path), LearningStore(path)


def services_for(services: Services, student: str) -> Services:
    """The shared services, with this student's own chats and progress."""
    folder = _students_dir(services.tutor.settings)
    conversations, learning = _stores(folder / f"{student}.db")
    return replace(
        services,
        conversations=conversations,
        learning=Learning(services.learning.bank, learning),
    )
