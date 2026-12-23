"""The model manager: downloads against a real local server, switching, and the API."""

from __future__ import annotations

import hashlib
import sys
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from stem_tutor.api.app import create_app
from stem_tutor.config import Settings, home_dir
from stem_tutor.llm import create_provider
from stem_tutor.llm.base import GenerationParams
from stem_tutor.llm.fake import FakeProvider
from stem_tutor.llm.llama_cpp import LlamaCppProvider
from stem_tutor.llm.selection import ModelSelection
from stem_tutor.models import CATALOG, CatalogModel, ModelError, ModelManager
from stem_tutor.models import manager as manager_module
from stem_tutor.models.catalog import recommend
from stem_tutor.models.download import DownloadError, _HTTPSOnly, download
from stem_tutor.rag.hybrid import HybridRetriever

CONTENT = b"GGUF" + bytes(range(256)) * 12_000  # about 3 MB: several blocks


class Server:
    """Serves CONTENT, with switches for the ways a real download goes wrong."""

    def __init__(self) -> None:
        self.ranges: list[str | None] = []
        self.support_ranges = True
        self.cut_after: int | None = None
        self.body = CONTENT
        self.gate = threading.Event()
        self.gate.set()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                header = self.headers.get("Range")
                outer.ranges.append(header)
                start = int(header[6:-1]) if header and outer.support_ranges else 0
                body = outer.body[start:]
                self.send_response(206 if start else 200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if outer.cut_after is not None:
                    self.wfile.write(body[: outer.cut_after])
                    return
                half = len(body) // 2
                try:
                    self.wfile.write(body[:half])
                    self.wfile.flush()
                    outer.gate.wait(5)
                    self.wfile.write(body[half:])
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def log_message(self, *_: Any) -> None:
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}/m.gguf"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


@pytest.fixture
def server() -> Iterator[Server]:
    s = Server()
    yield s
    s.gate.set()
    s.httpd.shutdown()
    s.httpd.server_close()


@pytest.fixture
def entry(server: Server) -> CatalogModel:
    return replace(
        CATALOG[0],
        id="tiny",
        filename="tiny.gguf",
        url=server.url,
        size_bytes=len(CONTENT),
        sha256=hashlib.sha256(CONTENT).hexdigest(),
    )


@pytest.fixture
def llama(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """A stand-in llama_cpp module. Returns the list of model paths it was asked to load."""
    loaded: list[str] = []

    class Llama:
        def __init__(self, model_path: str, **_: Any) -> None:
            loaded.append(Path(model_path).name)
            self.path = Path(model_path).name

        def create_chat_completion(self, **_: Any) -> Iterator[dict[str, Any]]:
            yield {"choices": [{"delta": {"content": f"from {self.path}"}}]}

    monkeypatch.setitem(sys.modules, "llama_cpp", SimpleNamespace(Llama=Llama))  # type: ignore[arg-type]
    # find_spec() needs a real spec on the stand-in module.
    monkeypatch.setattr(
        manager_module, "importlib", SimpleNamespace(util=SimpleNamespace(find_spec=lambda _: True))
    )
    return loaded


def wait_until(condition: Callable[[], bool], timeout: float = 5) -> None:
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.005)


def make_manager(tmp_path: Path, *catalog: CatalogModel, load: bool = True) -> ModelManager:
    models = tmp_path / "models"
    return ModelManager(
        LlamaCppProvider(models / "model.gguf"),
        models,
        ModelSelection(tmp_path / "model.json"),
        catalog,
        allow_http=True,
        load_models=load,
    )


class TestDownload:
    def fetch(self, entry: CatalogModel, target: Path, **changes: Any) -> list[int]:
        seen: list[int] = []
        args = {"url": entry.url, "size": entry.size_bytes, "sha256": entry.sha256} | changes
        download(
            target=target,
            cancel=threading.Event(),
            on_progress=seen.append,
            allow_http=True,
            **args,
        )
        return seen

    def test_downloads_and_verifies(self, entry: CatalogModel, tmp_path: Path) -> None:
        target = tmp_path / "new" / "m.gguf"
        seen = self.fetch(entry, target)
        assert target.read_bytes() == CONTENT
        assert seen == sorted(seen)
        assert seen[-1] == len(CONTENT)
        assert [p.name for p in target.parent.iterdir()] == ["m.gguf"]

    def test_resumes_where_it_stopped(
        self, server: Server, entry: CatalogModel, tmp_path: Path
    ) -> None:
        target = tmp_path / "m.gguf"
        server.cut_after = 100_000
        with pytest.raises(DownloadError, match="Try again"):
            self.fetch(entry, target)
        assert not target.exists()
        assert (tmp_path / "m.gguf.part").stat().st_size == 100_000

        server.cut_after = None
        assert self.fetch(entry, target)[0] == 100_000
        assert server.ranges == [None, "bytes=100000-"]
        assert target.read_bytes() == CONTENT

    def test_restarts_when_the_server_ignores_ranges(
        self, server: Server, entry: CatalogModel, tmp_path: Path
    ) -> None:
        server.support_ranges = False
        (tmp_path / "m.gguf.part").write_bytes(b"x" * 5000)
        self.fetch(entry, tmp_path / "m.gguf")
        assert (tmp_path / "m.gguf").read_bytes() == CONTENT

    def test_wrong_checksum_is_deleted(
        self, server: Server, entry: CatalogModel, tmp_path: Path
    ) -> None:
        server.body = CONTENT[:-1] + b"!"
        with pytest.raises(DownloadError, match="checksum"):
            self.fetch(entry, tmp_path / "m.gguf")
        assert list(tmp_path.iterdir()) == []

    def test_too_much_data(self, entry: CatalogModel, tmp_path: Path) -> None:
        with pytest.raises(DownloadError, match="more data"):
            self.fetch(entry, tmp_path / "m.gguf", size=1000)

    def test_not_enough_disk(self, entry: CatalogModel, tmp_path: Path) -> None:
        with pytest.raises(DownloadError, match="disk space"):
            self.fetch(entry, tmp_path / "m.gguf", size=10**18)

    def test_https_only(self, entry: CatalogModel, tmp_path: Path) -> None:
        with pytest.raises(DownloadError, match="HTTPS"):
            download(
                entry.url,
                tmp_path / "m.gguf",
                entry.size_bytes,
                entry.sha256,
                cancel=threading.Event(),
                on_progress=lambda _: None,
            )
        with pytest.raises(DownloadError, match="insecure"):
            _HTTPSOnly().redirect_request(
                None, None, 302, "", {}, "http://example.org/m.gguf"  # type: ignore[arg-type]
            )  # fmt: skip


class TestCatalog:
    def test_entries_are_pinned(self) -> None:
        for m in CATALOG:
            assert m.url.startswith("https://huggingface.co/")
            assert "/resolve/main/" not in m.url  # a commit, not a moving branch
            assert m.url.endswith(m.filename)
            assert len(m.sha256) == 64
        assert len({m.id for m in CATALOG}) == len(CATALOG)

    @pytest.mark.parametrize(
        ("ram", "expected"),
        [
            (1.0, None), (3.8, "qwen2.5-1.5b"), (2.0, "qwen2.5-0.5b"),
            (7.7, "qwen2.5-1.5b"), (15.6, "phi-3-mini"), (64.0, "phi-3-mini"),
            (None, "qwen2.5-0.5b"),
        ],
    )  # fmt: skip
    def test_recommendation(self, ram: float | None, expected: str | None) -> None:
        best = recommend(CATALOG, ram)
        assert (best and best.id) == expected


class TestManager:
    def test_first_download_is_used_at_once(
        self, entry: CatalogModel, tmp_path: Path, llama: list[str]
    ) -> None:
        m = make_manager(tmp_path, entry)
        m.start_download("tiny")
        m.wait(10)
        assert m.download is not None
        assert m.download.status == "done"
        wait_until(lambda: m.llm.is_ready)
        assert llama == ["tiny.gguf"]
        assert m.selection.get("llama_cpp") == "tiny.gguf"
        (info,) = m.models()
        assert (info.installed, info.active) == (True, True)

    def test_cancel_keeps_the_part_and_continues(
        self, server: Server, entry: CatalogModel, tmp_path: Path, llama: list[str]
    ) -> None:
        server.gate.clear()
        m = make_manager(tmp_path, entry)
        m.start_download("tiny")
        wait_until(lambda: m.download is not None and m.download.received_bytes > 0)
        with pytest.raises(ModelError, match="still running"):
            m.start_download("tiny")
        m.cancel_download()
        server.gate.set()
        m.wait(10)
        assert m.download is not None
        assert m.download.status == "cancelled"
        assert m.models()[0].partial_bytes > 0
        m.start_download("tiny")
        m.wait(10)
        assert m.download.status == "done"
        assert server.ranges[-1] is not None

    def test_failure_is_reported(
        self, server: Server, entry: CatalogModel, tmp_path: Path, llama: list[str]
    ) -> None:
        server.httpd.shutdown()
        server.httpd.server_close()
        m = make_manager(tmp_path, entry)
        m.start_download("tiny")
        m.wait(10)
        assert m.download is not None
        assert m.download.status == "failed"
        assert "interrupted" in (m.download.error or "")

    def test_switch_and_delete(self, tmp_path: Path, llama: list[str]) -> None:
        m = make_manager(tmp_path)
        m.models_dir.mkdir()
        for name in ("model.gguf", "other.gguf"):
            (m.models_dir / name).write_bytes(b"GGUF....")
        (m.models_dir / "broken.gguf").write_bytes(b"<html>")
        m.llm.load()
        params = GenerationParams()
        assert m.llm.generate("hi", params) == "from model.gguf"

        m.activate("other.gguf")
        assert m.llm.error is None
        assert m.llm.generate("hi", params) in ("from model.gguf", "from other.gguf")
        wait_until(lambda: m.llm.is_ready)
        assert m.llm.generate("hi", params) == "from other.gguf"
        assert {i.filename for i in m.models() if i.active} == {"other.gguf"}

        with pytest.raises(ModelError, match="in use"):
            m.delete("other.gguf")
        with pytest.raises(ModelError, match="not a valid GGUF"):
            m.activate("broken.gguf")
        m.delete("model.gguf")
        assert not (m.models_dir / "model.gguf").exists()

    @pytest.mark.parametrize("name", ["../secret.gguf", "/etc/passwd", "missing.gguf", "notes.txt"])
    def test_only_installed_model_files(self, tmp_path: Path, name: str) -> None:
        m = make_manager(tmp_path)
        m.models_dir.mkdir()
        (tmp_path / "secret.gguf").write_bytes(b"GGUF")
        (m.models_dir / "notes.txt").write_text("mine")
        for action in (m.activate, m.delete):
            with pytest.raises(ModelError, match="not installed"):
                action(name)
        assert (tmp_path / "secret.gguf").exists()

    def test_other_providers(self, tmp_path: Path) -> None:
        m = ModelManager(FakeProvider(), tmp_path, ModelSelection(tmp_path / "s.json"))
        assert m.models() == []
        assert not m.can_download
        with pytest.raises(ModelError):
            m.start_download("phi-3-mini")
        with pytest.raises(ModelError):
            m.activate("x.gguf")


class TestSelection:
    def test_choice_survives_a_restart(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("STEM_TUTOR_MODEL_PATH", raising=False)
        settings = Settings(data_dir=tmp_path, _env_file=None)  # type: ignore[call-arg]
        monkeypatch.setattr(Settings, "models_dir", tmp_path)
        ModelSelection(settings.model_selection_path).set("llama_cpp", "picked.gguf")
        default = create_provider(settings)
        assert isinstance(default, LlamaCppProvider)
        assert default.model_path == settings.model_path  # the file is gone: use the default

        (tmp_path / "picked.gguf").write_bytes(b"GGUF")
        picked = create_provider(settings)
        assert isinstance(picked, LlamaCppProvider)
        assert picked.model_path.name == "picked.gguf"

        explicit = create_provider(Settings(data_dir=tmp_path, model_path=tmp_path / "env.gguf"))
        assert isinstance(explicit, LlamaCppProvider)
        assert explicit.model_path.name == "env.gguf"

    @pytest.mark.parametrize("content", ["not json", "[1]", '{"llama_cpp": 3}'])
    def test_damaged_file_is_ignored(self, tmp_path: Path, content: str) -> None:
        path = tmp_path / "s.json"
        path.write_text(content)
        assert ModelSelection(path).get("llama_cpp") is None


class TestAPI:
    @pytest.fixture
    def app_client(
        self, settings: Settings, retriever: HybridRetriever, llama: list[str]
    ) -> Iterator[TestClient]:
        llm = LlamaCppProvider(settings.model_path)
        app = create_app(settings, llm=llm, retriever=retriever, preload_model=False)
        with TestClient(app) as c:
            yield c

    def test_download_flow(self, app_client: TestClient, entry: CatalogModel) -> None:
        models: ModelManager = app_client.app.state.services.models  # type: ignore[attr-defined]
        models.catalog, models.allow_http = (entry,), True
        before = app_client.get("/v1/models").json()
        assert (before["can_download"], before["runtime_installed"]) == (True, True)
        assert before["models"][0]["installed"] is False

        r = app_client.post("/v1/models/download", json={"id": "tiny"})
        assert r.status_code == 202
        models.wait(10)
        after = app_client.get("/v1/models").json()
        assert after["download"]["status"] == "done"
        assert after["models"][0]["active"] is True
        wait_until(lambda: app_client.get("/v1/health").json()["llm"]["ready"])

        assert app_client.delete("/v1/models/tiny.gguf").status_code == 409  # in use
        r = app_client.post("/v1/models/activate", json={"filename": "nope.gguf"})
        assert r.status_code == 409
        assert app_client.delete("/v1/models/download").status_code == 200

    def test_urls_are_never_accepted(self, app_client: TestClient) -> None:
        r = app_client.post("/v1/models/download", json={"id": "https://example.org/x.gguf"})
        assert r.status_code == 409
        # A web page can only send this kind of request without asking the browser first.
        r = app_client.post(
            "/v1/models/download",
            content='{"id": "phi-3-mini"}',
            headers={"Content-Type": "text/plain"},
        )
        assert r.status_code == 422

    def test_fake_provider(self, client: TestClient) -> None:
        body = client.get("/v1/models").json()
        assert (body["models"], body["can_download"]) == ([], False)


def test_installed_package_keeps_data_in_the_home_folder(tmp_path: Path) -> None:
    assert home_dir(tmp_path / "site-packages") == Path.home() / ".stem-tutor"
    (tmp_path / "pyproject.toml").touch()
    assert home_dir(tmp_path) == tmp_path  # a source checkout
