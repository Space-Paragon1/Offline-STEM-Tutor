from __future__ import annotations

import io
import time
from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from stem_tutor.api.app import create_app
from stem_tutor.config import Settings
from stem_tutor.learning.models import Pack
from stem_tutor.llm.fake import FakeProvider
from stem_tutor.rag.embeddings import Matrix
from stem_tutor.rag.hybrid import HybridRetriever
from stem_tutor.storage.documents import DocumentError, DocumentLibrary, safe_filename
from stem_tutor.storage.pack_documents import sync_pack_documents


class TestSafeFilename:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("notes.md", "notes.md"),
            ("../../etc/evil.txt", "evil.txt"),
            ("C:\\Users\\me\\Organic Chem.pdf", "Organic Chem.pdf"),
            ("weird<>name?.PDF", "weird_name_.PDF"),
            (".hidden.md", "hidden.md"),  # never creates a hidden file
        ],
    )
    def test_cleans(self, raw: str, expected: str) -> None:
        assert safe_filename(raw) == expected

    @pytest.mark.parametrize("raw", ["", ".md", "script.py", "noext", "../"])
    def test_rejects(self, raw: str) -> None:
        with pytest.raises(DocumentError):
            safe_filename(raw)


class TestLibrary:
    def test_save_list_delete(self, tmp_path: Path) -> None:
        lib = DocumentLibrary(tmp_path / "docs")
        info = lib.save("a.md", io.BytesIO(b"# Hello"))
        assert (info.name, info.kind, info.size_bytes) == ("a.md", "md", 7)
        assert [d.name for d in lib.documents()] == ["a.md"]
        assert lib.delete("a.md")
        assert lib.documents() == []
        assert not lib.delete("a.md")

    def test_size_limit_leaves_no_partial_file(self, tmp_path: Path) -> None:
        lib = DocumentLibrary(tmp_path, max_bytes=10)
        with pytest.raises(DocumentError, match="limit"):
            lib.save("big.txt", io.BytesIO(b"x" * 11))
        assert list(tmp_path.iterdir()) == []

    def test_empty_file_rejected(self, tmp_path: Path) -> None:
        with pytest.raises(DocumentError, match="empty"):
            DocumentLibrary(tmp_path).save("a.txt", io.BytesIO(b""))

    def test_path_for_never_escapes(self, tmp_path: Path) -> None:
        docs = tmp_path / "docs"
        docs.mkdir()
        (tmp_path / "secret.txt").write_text("nope")
        lib = DocumentLibrary(docs)
        assert lib.path_for("../secret.txt") is None
        assert lib.path_for("missing.pdf") is None


class TestDocumentAPI:
    def test_list_with_chunk_counts(self, client: TestClient) -> None:
        docs = {d["name"]: d for d in client.get("/v1/documents").json()}
        assert set(docs) == {"phenol.txt", "recursion.md", "sorting.md"}
        assert all(d["chunks"] >= 1 for d in docs.values())

    def test_upload_reindexes(self, client: TestClient) -> None:
        r = client.post(
            "/v1/documents",
            files=[
                ("files", ("queues.md", b"A queue is first-in, first-out (FIFO).", "text/markdown"))
            ],
        )
        assert r.status_code == 201
        assert "queues.md" in {d["name"] for d in r.json()["documents"]}

        answer = client.post("/v1/ask", json={"question": "what is a FIFO queue"}).json()
        assert answer["citations"][0]["source"] == "queues.md"

    def test_upload_rejects_bad_type(self, client: TestClient) -> None:
        r = client.post(
            "/v1/documents", files=[("files", ("x.exe", b"MZ", "application/octet-stream"))]
        )
        assert r.status_code == 400
        assert "Unsupported file type" in r.json()["detail"]

    def test_delete_reindexes(self, client: TestClient) -> None:
        r = client.delete("/v1/documents/phenol.txt")
        assert r.status_code == 200
        assert "phenol.txt" not in {d["name"] for d in r.json()["documents"]}
        assert client.get("/v1/health").json()["index"]["documents"] == 2
        assert client.delete("/v1/documents/phenol.txt").status_code == 404

    def test_open_file(self, client: TestClient) -> None:
        r = client.get("/v1/documents/recursion.md/file")
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/markdown")
        assert r.headers["content-disposition"].startswith("inline")
        assert "base case" in r.text

    def test_open_file_traversal(self, client: TestClient) -> None:
        assert client.get("/v1/documents/..%2Ftutor.db/file").status_code == 404


class TestSwitchingDocuments:
    QUESTION: ClassVar = {"question": "why is phenol weakly acidic", "subject": "cs"}

    def sources(self, client: TestClient) -> set[str]:
        body = client.post("/v1/ask", json=self.QUESTION).json()
        return {c["source"] for c in body["citations"]}

    def test_off_and_on(self, client: TestClient, retriever: HybridRetriever) -> None:
        assert "phenol.txt" in self.sources(client)
        r = client.patch("/v1/documents/phenol.txt", json={"enabled": False})
        assert r.json()["enabled"] is False
        assert "phenol.txt" not in self.sources(client)
        # The choice survives a restart and a re-index.
        client.post("/v1/ingest")
        assert HybridRetriever(retriever.index_dir).disabled == {"phenol.txt"}
        client.patch("/v1/documents/phenol.txt", json={"enabled": True})
        assert "phenol.txt" in self.sources(client)

    def test_deleting_forgets_the_switch(
        self, client: TestClient, retriever: HybridRetriever
    ) -> None:
        client.patch("/v1/documents/phenol.txt", json={"enabled": False})
        client.delete("/v1/documents/phenol.txt")
        assert retriever.disabled == frozenset()

    def test_unknown_document(self, client: TestClient) -> None:
        assert client.patch("/v1/documents/x.md", json={"enabled": False}).status_code == 404

    def test_progress(
        self, client: TestClient, retriever: HybridRetriever, settings: Settings
    ) -> None:
        assert client.get("/v1/documents/progress").json()["active"] is False
        seen = []
        encoder = retriever.encoder
        assert encoder is not None

        class Spy:
            model_name = encoder.model_name

            def encode(self, texts: Sequence[str]) -> Matrix:
                seen.append(client.get("/v1/documents/progress").json())
                return encoder.encode(texts)

        retriever.encoder = Spy()
        retriever.rebuild(settings.docs_dir, 200, 40)
        assert seen[0] == {
            "active": True, "stage": "embedding", "done": 0, "total": 4, "current": None,
        }  # fmt: skip
        assert retriever.progress is None

    def test_failed_embedding_keeps_keyword_search(
        self, retriever: HybridRetriever, settings: Settings
    ) -> None:
        class Broken:
            model_name = "broken"

            def encode(self, texts: Sequence[str]) -> Matrix:
                raise OSError("no network")

        retriever.encoder = Broken()
        assert retriever.rebuild(settings.docs_dir, 200, 40) == 4
        assert not retriever.has_vectors
        assert not (retriever.index_dir / "embeddings.npy").exists()
        assert retriever.retrieve("phenol")[0].chunk.source == "phenol.txt"


class TestPackDocuments:
    def pack(self, *docs: tuple[str, str]) -> Pack:
        return Pack.model_validate({
            "id": "p", "name": "P", "version": "1.0.0",
            "skills": [{"id": "s", "name": "S", "subject": "cs"}],
            "documents": [{"name": n, "text": t} for n, t in docs],
        })  # fmt: skip

    def test_sync(self, tmp_path: Path) -> None:
        target = tmp_path / "pack-docs"
        assert not sync_pack_documents([self.pack()], target)
        assert sync_pack_documents([self.pack(("a.md", "one"), ("b.txt", "two"))], target)
        assert not sync_pack_documents([self.pack(("a.md", "one"), ("b.txt", "two"))], target)
        assert sync_pack_documents([self.pack(("a.md", "new"))], target)
        assert {p.name: p.read_text() for p in target.iterdir()} == {"p - a.md": "new"}

    @pytest.mark.parametrize("name", ["../a.md", "a/b.md", "a.exe", ".md", ""])
    def test_names_are_checked(self, name: str) -> None:
        with pytest.raises(ValidationError):
            self.pack((name, "text"))

    def test_duplicate_names(self) -> None:
        with pytest.raises(ValidationError, match="unique"):
            self.pack(("a.md", "1"), ("A.md", "2"))

    def test_in_the_app(
        self, settings: Settings, retriever: HybridRetriever, fake_llm: FakeProvider
    ) -> None:
        settings.enable_pack_documents = True
        app = create_app(settings, llm=fake_llm, retriever=retriever, preload_model=False)
        name = "intro-math - quadratic-equations.md"
        with TestClient(app) as c:
            for _ in range(200):  # indexed in the background on first start
                docs = {d["name"]: d for d in c.get("/v1/documents").json()}
                if docs[name]["chunks"]:
                    break
                time.sleep(0.01)
            assert docs[name]["origin"] == "pack"
            assert docs["phenol.txt"]["origin"] == "upload"
            body = {"question": "what does the discriminant tell you", "subject": "math"}
            sources = [x["source"] for x in c.post("/v1/ask", json=body).json()["citations"]]
            assert sources[0] == name
            # Notes from other subjects' packs stay out; the student's own files don't.
            assert not any(x.startswith(("intro-cs", "intro-chemistry")) for x in sources)
            assert c.get(f"/v1/documents/{name}/file").status_code == 200
            assert c.delete(f"/v1/documents/{name}").status_code == 409
            assert {p["documents"] for p in c.get("/v1/packs").json()} == {2, 5}
