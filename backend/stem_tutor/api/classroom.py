"""Classroom mode: one server, many students on the same network.

There are no accounts. Each browser gets a random id in a cookie, and its chats and
progress live in a database of their own. Everything that would affect the whole class
(documents, models, the code runner, other people's questions) is off over HTTP: the
teacher manages those with the ``stem-tutor`` command on the server.

This separates students from each other. It isn't a login: whoever uses a browser
profile sees what it saved, and anyone on the network can open the site.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import replace
from functools import lru_cache
from http.cookies import CookieError, SimpleCookie
from pathlib import Path

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from stem_tutor.api.deps import Services
from stem_tutor.config import Settings
from stem_tutor.learning import Learning
from stem_tutor.storage.conversations import ConversationStore
from stem_tutor.storage.learning import LearningStore

COOKIE = "stem_tutor_student"
_COOKIE_DAYS = 365
_ID_RE = re.compile(r"[0-9a-f]{32}")  # also what makes it safe as a file name

# Anything not listed is refused, so a route added later is closed until someone decides.
_SHARED = re.compile(  # the same for everyone; needs no student
    r"GET /v1/(health|tools|packs|structures\.svg|documents|documents/progress"
    r"|documents/[^/]+/file)"
    r"|POST /v1/tools/[^/]+/call"
)
_OWN = re.compile(  # reads or changes only the student's own data
    r"(GET|POST) /v1/conversations"
    r"|(GET|PATCH|DELETE) /v1/conversations/[^/]+"
    r"|GET /v1/conversations/[^/]+/export"
    r"|POST /v1/(ask|ask/stream|quiz|quiz/write|quiz/answer)"
    r"|GET /v1/(skills|progress)"
    r"|DELETE /v1/progress"
)


def classroom_settings(settings: Settings) -> Settings:
    """Traces hold everyone's questions, and the code runner isn't a security boundary."""
    return settings.model_copy(update={"enable_tracing": False, "enable_code_runner": False})


def _student_id(headers: Headers) -> str | None:
    try:
        cookie = SimpleCookie(headers.get("cookie", "")).get(COOKIE)
    except CookieError:
        return None
    return cookie.value if cookie and _ID_RE.fullmatch(cookie.value) else None


class ClassroomMiddleware:
    """Hands out student ids with the page, and refuses what students may not do."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        student = _student_id(Headers(scope=scope))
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


@lru_cache(maxsize=256)
def _stores(path: Path) -> tuple[ConversationStore, LearningStore]:
    return ConversationStore(path), LearningStore(path)


def services_for(services: Services, student: str) -> Services:
    """The shared services, with this student's own chats and progress."""
    folder = services.tutor.settings.data_dir / "students"
    conversations, learning = _stores(folder / f"{student}.db")
    return replace(
        services,
        conversations=conversations,
        learning=Learning(services.learning.bank, learning),
    )
