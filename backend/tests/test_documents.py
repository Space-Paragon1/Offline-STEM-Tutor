from __future__ import annotations

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from stem_tutor.storage.documents import DocumentError, DocumentLibrary, safe_filename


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
