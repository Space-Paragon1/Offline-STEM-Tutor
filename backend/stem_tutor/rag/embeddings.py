"""Semantic retrieval with sentence embeddings.

Embeddings are stored as a plain ``.npy`` matrix with a small JSON sidecar,
never as a pickle.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

import numpy as np
import numpy.typing as npt

log = logging.getLogger(__name__)

Matrix = npt.NDArray[np.float32]


class Encoder(Protocol):
    model_name: str

    def encode(self, texts: Sequence[str]) -> Matrix:
        """Return L2-normalised embeddings, one row per text."""
        ...


class SentenceTransformerEncoder:
    """Loads the model once and reuses it for every query."""

    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        self._model: Any = None
        self._lock = threading.Lock()

    def _get_model(self) -> Any:
        with self._lock:
            if self._model is None:
                from sentence_transformers import SentenceTransformer

                log.info("Loading embedding model %s", self.model_name)
                self._model = SentenceTransformer(self.model_name)
            return self._model

    def encode(self, texts: Sequence[str]) -> Matrix:
        model = self._get_model()
        embs = model.encode(list(texts), batch_size=32, normalize_embeddings=True)
        return np.asarray(embs, dtype=np.float32)


class VectorIndex:
    def __init__(self, embeddings: Matrix, model_name: str) -> None:
        self.embeddings = embeddings
        self.model_name = model_name

    @property
    def size(self) -> int:
        return int(self.embeddings.shape[0])

    @classmethod
    def build(cls, texts: Sequence[str], encoder: Encoder) -> VectorIndex:
        embs = encoder.encode(texts) if texts else np.zeros((0, 0), dtype=np.float32)
        return cls(embs, encoder.model_name)

    def search(self, query: str, encoder: Encoder, k: int) -> list[tuple[int, float]]:
        if self.size == 0:
            return []
        q = encoder.encode([query])[0]
        scores = self.embeddings @ q
        top = np.argsort(-scores)[:k]
        return [(int(i), float(scores[i])) for i in top]

    def save(self, index_dir: Path) -> None:
        index_dir.mkdir(parents=True, exist_ok=True)
        np.save(index_dir / "embeddings.npy", self.embeddings, allow_pickle=False)
        meta = {"model_name": self.model_name, "count": self.size}
        (index_dir / "embeddings.json").write_text(json.dumps(meta), encoding="utf-8")

    @classmethod
    def load(cls, index_dir: Path) -> VectorIndex | None:
        npy, meta_path = index_dir / "embeddings.npy", index_dir / "embeddings.json"
        if not npy.exists() or not meta_path.exists():
            return None
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        embs = np.load(npy, allow_pickle=False).astype(np.float32, copy=False)
        return cls(embs, str(meta["model_name"]))
