from __future__ import annotations

import hashlib
from collections.abc import Iterator, Sequence
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from stem_tutor.api.app import create_app
from stem_tutor.config import Settings
from stem_tutor.llm.fake import FakeProvider
from stem_tutor.rag.chunking import tokenize
from stem_tutor.rag.embeddings import Matrix
from stem_tutor.rag.hybrid import HybridRetriever
from stem_tutor.tools.base import default_registry

DOCS = {
    "recursion.md": (
        "Recursion is when a function calls itself. Every recursive function needs a base "
        "case that stops the recursion, and a recursive case that moves toward the base case. "
        "The factorial function is a classic example of recursion."
    ),
    "phenol.txt": (
        "Phenol is an aromatic compound with a hydroxyl group bonded directly to a benzene "
        "ring. Phenol is weakly acidic because the phenoxide ion is stabilised by resonance."
    ),
    "sorting.md": (
        "Merge sort divides the array in half, sorts each half, and merges the results. "
        "Quicksort picks a pivot and partitions the array around it."
    ),
}


class HashEncoder:
    """A tiny deterministic bag-of-words encoder, so tests never download a model."""

    model_name = "hash-encoder"
    dim = 64

    def encode(self, texts: Sequence[str]) -> Matrix:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            for tok in tokenize(text):
                h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
                out[row, h % self.dim] += 1.0
            norm = np.linalg.norm(out[row])
            if norm:
                out[row] /= norm
        return out


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    docs = tmp_path / "docs"
    docs.mkdir()
    for name, text in DOCS.items():
        (docs / name).write_text(text, encoding="utf-8")
    return tmp_path


@pytest.fixture
def settings(data_dir: Path) -> Settings:
    return Settings(
        llm_provider="fake",
        data_dir=data_dir,
        enable_vector_search=False,
        enable_pack_documents=False,
        model_path=data_dir / "models" / "model.gguf",
        chunk_size=200,
        chunk_overlap=40,
    )


@pytest.fixture
def retriever(settings: Settings) -> HybridRetriever:
    r = HybridRetriever(settings.index_dir, HashEncoder())
    r.rebuild(settings.docs_dir, settings.chunk_size, settings.chunk_overlap)
    return r


@pytest.fixture
def fake_llm() -> FakeProvider:
    return FakeProvider()


@pytest.fixture
def client(
    settings: Settings, retriever: HybridRetriever, fake_llm: FakeProvider
) -> Iterator[TestClient]:
    app = create_app(
        settings,
        llm=fake_llm,
        retriever=retriever,
        tools=default_registry(load_plugins=False),  # independent of installed plugins
        preload_model=False,
    )
    with TestClient(app) as c:
        yield c
