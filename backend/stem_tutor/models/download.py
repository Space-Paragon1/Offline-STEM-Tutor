"""Downloading one large file safely: HTTPS only, resumable, and checked by SHA-256."""

from __future__ import annotations

import hashlib
import shutil
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

BLOCK = 1024 * 1024
SPARE_BYTES = 200 * 1024 * 1024  # leave some disk space for everything else


class DownloadError(Exception):
    """The download failed; the message is meant for the student."""


class DownloadCancelledError(Exception):
    pass


class _HTTPSOnly(urllib.request.HTTPRedirectHandler):
    """Refuses a redirect that would drop encryption."""

    def redirect_request(
        self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> urllib.request.Request | None:
        if urlsplit(newurl).scheme != "https":
            raise DownloadError("The download server redirected to an insecure address.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, offset: int, allow_http: bool) -> Any:
    if urlsplit(url).scheme != "https" and not allow_http:
        raise DownloadError("Models are only downloaded over HTTPS.")
    headers = {"User-Agent": "stem-tutor"}
    if offset:
        headers["Range"] = f"bytes={offset}-"
    handlers = [] if allow_http else [_HTTPSOnly()]
    opener = urllib.request.build_opener(*handlers)
    return opener.open(urllib.request.Request(url, headers=headers), timeout=30)


def file_sha256(path: Path, cancel: threading.Event | None = None) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(BLOCK):
            if cancel is not None and cancel.is_set():
                raise DownloadCancelledError
            digest.update(block)
    return digest.hexdigest()


def download(
    url: str,
    target: Path,
    size: int,
    sha256: str,
    *,
    cancel: threading.Event,
    on_progress: Callable[[int], None],
    on_verify: Callable[[], None] = lambda: None,
    allow_http: bool = False,
) -> None:
    """Fetch ``url`` into ``target``, or raise and leave ``target`` untouched.

    Bytes go to ``<target>.part``. If the download is cancelled or the connection
    drops, that file stays and the next call continues from where it ended.
    ``allow_http`` exists for tests against a local server.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    if have > size:
        part.unlink()
        have = 0

    free = shutil.disk_usage(target.parent).free
    if free < size - have + SPARE_BYTES:
        need = (size - have + SPARE_BYTES) / 1e9
        raise DownloadError(
            f"Not enough disk space: {need:.1f} GB needed, {free / 1e9:.1f} GB free."
        )

    on_progress(have)
    if have < size:
        try:
            _fetch(url, part, have, size, cancel, on_progress, allow_http)
        except urllib.error.HTTPError as e:
            raise DownloadError(f"The download server answered with an error ({e.code}).") from e
        except (urllib.error.URLError, OSError) as e:
            reason = getattr(e, "reason", e)
            raise DownloadError(
                f"The download was interrupted ({reason}). Try again to continue it."
            ) from e

    if part.stat().st_size < size:
        raise DownloadError("The connection closed early. Try again to continue the download.")
    on_verify()
    if file_sha256(part, cancel) != sha256:
        part.unlink()
        raise DownloadError(
            "The downloaded file doesn't match its published checksum, so it was deleted."
        )
    part.replace(target)


def _fetch(
    url: str,
    part: Path,
    have: int,
    size: int,
    cancel: threading.Event,
    on_progress: Callable[[int], None],
    allow_http: bool,
) -> None:
    with _open(url, have, allow_http) as resp:
        if have and resp.status != 206:  # the server ignored the range: start over
            have = 0
        with part.open("ab" if have else "wb") as out:
            while block := resp.read(BLOCK):
                if cancel.is_set():
                    raise DownloadCancelledError
                have += len(block)
                if have > size:
                    raise DownloadError("The server sent more data than expected.")
                out.write(block)
                on_progress(have)
