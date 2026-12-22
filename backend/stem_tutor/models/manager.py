"""The model manager behind ``/v1/models``: list, download, switch and delete."""

from __future__ import annotations

import importlib.util
import logging
import os
import sys
import threading
import urllib.error
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

from stem_tutor.llm.base import LLMProvider
from stem_tutor.llm.llama_cpp import LlamaCppProvider
from stem_tutor.llm.ollama import OllamaProvider
from stem_tutor.llm.selection import ModelSelection
from stem_tutor.models.catalog import CATALOG, CatalogModel, recommend
from stem_tutor.models.download import DownloadCancelledError, DownloadError, download

log = logging.getLogger(__name__)

GGUF_MAGIC = b"GGUF"
DownloadStatus = Literal["downloading", "verifying", "done", "failed", "cancelled"]


class ModelError(ValueError):
    """A request that can't be carried out; the message is meant for the student."""


@dataclass(frozen=True)
class DownloadState:
    model_id: str
    status: DownloadStatus
    received_bytes: int
    total_bytes: int
    error: str | None = None

    @property
    def running(self) -> bool:
        return self.status in ("downloading", "verifying")


@dataclass(frozen=True)
class ModelInfo:
    name: str
    filename: str  # for Ollama, the model's name
    size_bytes: int
    installed: bool
    active: bool
    id: str | None = None  # set for catalogue models
    description: str = ""
    license: str | None = None
    min_ram_gb: float | None = None
    recommended: bool = False
    partial_bytes: int = 0  # an unfinished download that can be continued


def total_ram_gb() -> float | None:
    """Physical memory, or ``None`` when the platform doesn't say."""
    if sys.platform == "win32":
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [
                ("length", ctypes.c_ulong),
                ("load", ctypes.c_ulong),
                *((name, ctypes.c_ulonglong) for name in ("total", "avail", "a", "b", "c", "d")),
                ("e", ctypes.c_ulonglong),
            ]

        status = Status()
        status.length = ctypes.sizeof(Status)
        ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        return float(status.total) / 1024**3 if ok else None
    try:
        return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 1024**3
    except (ValueError, OSError):
        return None


def is_gguf(path: Path) -> bool:
    try:
        with path.open("rb") as f:
            return f.read(4) == GGUF_MAGIC
    except OSError:
        return False


class ModelManager:
    """Manages model files for llama.cpp, and model choice for Ollama.

    Downloads take a catalogue id, never a URL, so nothing that can reach the API
    can make the app fetch an arbitrary file.
    """

    def __init__(
        self,
        llm: LLMProvider,
        models_dir: Path,
        selection: ModelSelection,
        catalog: tuple[CatalogModel, ...] = CATALOG,
        *,
        allow_http: bool = False,
        load_models: bool = True,
    ) -> None:
        self.llm = llm
        self.models_dir = models_dir
        self.selection = selection
        self.catalog = catalog
        self.allow_http = allow_http
        self.load_models = load_models  # the CLI only records the choice
        self.ram_gb = total_ram_gb()
        self._lock = threading.Lock()
        self._state: DownloadState | None = None
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None

    # -- state ---------------------------------------------------------------
    @property
    def can_download(self) -> bool:
        return isinstance(self.llm, LlamaCppProvider)

    @property
    def can_switch(self) -> bool:
        return isinstance(self.llm, LlamaCppProvider | OllamaProvider)

    @property
    def runtime_installed(self) -> bool:
        if isinstance(self.llm, LlamaCppProvider):
            return self.llm.is_ready or importlib.util.find_spec("llama_cpp") is not None
        return True

    @property
    def download(self) -> DownloadState | None:
        return self._state

    def _active_path(self) -> Path | None:
        if isinstance(self.llm, LlamaCppProvider) and self.llm.model_path.exists():
            return self.llm.model_path.resolve()
        return None

    def models(self) -> list[ModelInfo]:
        if isinstance(self.llm, OllamaProvider):
            return self._ollama_models(self.llm)
        if not isinstance(self.llm, LlamaCppProvider):
            return []

        active = self._active_path()
        best = recommend(self.catalog, self.ram_gb)
        listed = []
        for m in self.catalog:
            path = self.models_dir / m.filename
            part = path.with_name(path.name + ".part")
            listed.append(
                ModelInfo(
                    name=m.name,
                    filename=m.filename,
                    size_bytes=m.size_bytes,
                    installed=path.is_file(),
                    active=path.resolve() == active,
                    id=m.id,
                    description=m.description,
                    license=m.license,
                    min_ram_gb=m.min_ram_gb,
                    recommended=m is best,
                    partial_bytes=part.stat().st_size if part.is_file() else 0,
                )
            )
        known = {m.filename for m in self.catalog}
        files = sorted(self.models_dir.glob("*.gguf")) if self.models_dir.is_dir() else []
        for path in files:
            if path.is_file() and path.name not in known:
                listed.append(
                    ModelInfo(
                        name=path.stem,
                        filename=path.name,
                        size_bytes=path.stat().st_size,
                        installed=True,
                        active=path.resolve() == active,
                        description="Added by you.",
                    )
                )
        return listed

    @staticmethod
    def _ollama_models(llm: OllamaProvider) -> list[ModelInfo]:
        try:
            names = llm.available_models()
        except (urllib.error.URLError, OSError):
            return []
        current = {llm.model, f"{llm.model}:latest"}
        return [ModelInfo(n, n, 0, installed=True, active=n in current) for n in sorted(names)]

    # -- downloads -----------------------------------------------------------
    def start_download(self, model_id: str) -> DownloadState:
        if not self.can_download:
            raise ModelError("Downloads are only available with the llama.cpp provider.")
        model = next((m for m in self.catalog if m.id == model_id), None)
        if model is None:
            raise ModelError(f"There is no model called {model_id!r} to download.")
        target = self.models_dir / model.filename
        with self._lock:
            if self._state is not None and self._state.running:
                raise ModelError("Another download is still running.")
            if target.exists():
                raise ModelError(f"{model.name} is already installed.")
            self._cancel = threading.Event()
            self._state = DownloadState(model.id, "downloading", 0, model.size_bytes)
            self._thread = threading.Thread(
                target=self._run, args=(model, target, self._cancel), daemon=True, name="model-dl"
            )
            self._thread.start()
            return self._state

    def cancel_download(self) -> None:
        self._cancel.set()

    def wait(self, timeout: float | None = None) -> None:
        """Block until the running download ends (for the CLI and tests)."""
        if self._thread is not None:
            self._thread.join(timeout)

    def _update(self, **changes: object) -> None:
        assert self._state is not None
        self._state = replace(self._state, **changes)  # type: ignore[arg-type]

    def _run(self, model: CatalogModel, target: Path, cancel: threading.Event) -> None:
        try:
            download(
                model.url,
                target,
                model.size_bytes,
                model.sha256,
                cancel=cancel,
                on_progress=lambda n: self._update(received_bytes=n),
                on_verify=lambda: self._update(status="verifying"),
                allow_http=self.allow_http,
            )
        except DownloadCancelledError:
            self._update(status="cancelled")
            return
        except DownloadError as e:
            log.warning("Downloading %s failed: %s", model.id, e)
            self._update(status="failed", error=str(e))
            return
        except Exception:
            log.exception("Downloading %s failed", model.id)
            self._update(status="failed", error="Something went wrong while downloading.")
            return
        log.info("Downloaded %s", model.filename)
        # On a first run there's nothing to switch away from, so start using it.
        if not self.llm.is_ready:
            self.activate(model.filename)
        self._update(status="done")

    # -- switching and deleting ----------------------------------------------
    def _installed_file(self, filename: str) -> Path:
        path = self.models_dir / filename
        if Path(filename).name != filename or path.suffix != ".gguf" or not path.is_file():
            raise ModelError(f"{filename!r} is not installed.")
        return path

    def activate(self, filename: str) -> None:
        """Switch models and remember the choice. Loading continues in the background."""
        if isinstance(self.llm, LlamaCppProvider):
            path = self._installed_file(filename)
            if not is_gguf(path):
                raise ModelError(f"{filename} is not a valid GGUF model file.")
            if self.load_models:
                self.llm.use(path)
            else:
                self.llm.model_path = path
        elif isinstance(self.llm, OllamaProvider):
            if filename not in {m.filename for m in self.models()}:
                raise ModelError(f"Ollama has no model {filename!r}.")
            self.llm.use(filename)
        else:
            raise ModelError("This provider has only one model.")
        self.selection.set(self.llm.name, filename)

    def delete(self, filename: str) -> None:
        if not self.can_download:
            raise ModelError("Models can only be deleted with the llama.cpp provider.")
        path = self._installed_file(filename)
        if path.resolve() == self._active_path():
            raise ModelError("This model is in use. Switch to another one first.")
        path.unlink()
