from __future__ import annotations

from pathlib import Path

import pytest

from stem_tutor.rag.bm25 import stem
from stem_tutor.rag.chunking import Chunk, chunk_documents, chunk_text, load_chunks, save_chunks
from stem_tutor.rag.hybrid import HybridRetriever, reciprocal_rank_fusion

from .conftest import HashEncoder


class TestChunking:
    def test_empty(self) -> None:
        assert chunk_text("   ") == []

    def test_short_text_is_one_chunk(self) -> None:
        assert chunk_text("hello world") == ["hello world"]

    def test_chunks_respect_size_and_word_boundaries(self) -> None:
        text = " ".join(f"word{i}" for i in range(400))
        chunks = chunk_text(text, chunk_size=200, overlap=40)
        assert len(chunks) > 1
        assert all(len(c) <= 200 for c in chunks)
        words = set(text.split())
        for c in chunks:
            assert set(c.split()) <= words  # no word was cut in half

    def test_chunks_overlap(self) -> None:
        text = " ".join(f"w{i}" for i in range(300))
        a, b = chunk_text(text, chunk_size=200, overlap=60)[:2]
        assert set(a.split()) & set(b.split())

    def test_covers_whole_text(self) -> None:
        text = " ".join(f"w{i}" for i in range(500))
        seen = set()
        for c in chunk_text(text, chunk_size=150, overlap=30):
            seen.update(c.split())
        assert seen == set(text.split())

    def test_overlap_must_be_smaller(self) -> None:
        with pytest.raises(ValueError, match="overlap"):
            chunk_text("abc", chunk_size=10, overlap=10)

    def test_chunk_documents_skips_unsupported_and_tiny(self, tmp_path: Path) -> None:
        (tmp_path / "a.md").write_text("A sufficiently long markdown document about loops.")
        (tmp_path / "tiny.txt").write_text("1")
        (tmp_path / "image.png").write_bytes(b"\x89PNG")
        chunks = chunk_documents(tmp_path)
        assert [c.source for c in chunks] == ["a.md"]
        assert chunks[0].id == "a.md::p0::c0"

    def test_jsonl_round_trip(self, tmp_path: Path) -> None:
        chunks = [Chunk("x::p1::c0", "x.pdf", 1, "héllo"), Chunk("y::p0::c0", "y.md", 0, "b")]
        path = tmp_path / "index" / "chunks.jsonl"
        save_chunks(chunks, path)
        assert load_chunks(path) == chunks

    def test_load_missing_file(self, tmp_path: Path) -> None:
        assert load_chunks(tmp_path / "nope.jsonl") == []


class TestRRF:
    def test_item_in_both_lists_wins(self) -> None:
        fused = reciprocal_rank_fusion([[1, 2, 3], [3, 4, 5]])
        assert fused[0][0] == 3

    def test_single_list_keeps_order(self) -> None:
        assert [i for i, _ in reciprocal_rank_fusion([[7, 8, 9]])] == [7, 8, 9]

    def test_scores_decrease(self) -> None:
        scores = [s for _, s in reciprocal_rank_fusion([[1, 2, 3], [2, 1, 4]])]
        assert scores == sorted(scores, reverse=True)

    def test_empty(self) -> None:
        assert reciprocal_rank_fusion([]) == []


class TestHybridRetriever:
    def test_bm25_only(self, data_dir: Path) -> None:
        r = HybridRetriever(data_dir / "index", encoder=None)
        r.rebuild(data_dir / "docs")
        hits = r.retrieve("why is phenol acidic", top_k=1)
        assert hits[0].chunk.source == "phenol.txt"
        assert hits[0].retrievers == ("bm25",)
        assert not r.has_vectors

    def test_hybrid_uses_both_retrievers(self, retriever: HybridRetriever) -> None:
        hits = retriever.retrieve("base case of a recursive function", top_k=2)
        assert hits[0].chunk.source == "recursion.md"
        assert set(hits[0].retrievers) == {"bm25", "vector"}

    def test_no_duplicate_chunks(self, retriever: HybridRetriever) -> None:
        hits = retriever.retrieve("merge sort quicksort pivot", top_k=5)
        ids = [h.chunk.id for h in hits]
        assert len(ids) == len(set(ids))

    def test_persists_and_reloads(self, retriever: HybridRetriever) -> None:
        reloaded = HybridRetriever(retriever.index_dir, HashEncoder())
        reloaded.load()
        assert len(reloaded.chunks) == len(retriever.chunks)
        assert reloaded.has_vectors
        assert not list(retriever.index_dir.glob("*.pkl"))  # no pickles on disk

    def test_ignores_vectors_from_other_model(self, retriever: HybridRetriever) -> None:
        other = HashEncoder()
        other.model_name = "different-model"
        reloaded = HybridRetriever(retriever.index_dir, other)
        reloaded.load()
        assert reloaded.chunks
        assert not reloaded.has_vectors

    def test_empty_index(self, tmp_path: Path) -> None:
        r = HybridRetriever(tmp_path / "index")
        r.load()
        assert r.retrieve("anything") == []


@pytest.mark.parametrize(
    "forms",
    [
        "function functions",
        "nest nested nesting",
        "stop stops stopped stopping",
        "base bases",
        "query queries",
        "gas gases",
        "add added adding",
        "class classes",
        "differentiate differentiates differentiated differentiating",
    ],
)
def test_forms_of_a_word_share_a_stem(forms: str) -> None:
    assert len({stem(w) for w in forms.split()}) == 1


def test_stemming_keeps_different_words_apart() -> None:
    assert stem("ionic") != stem("ionise")
    for word in ("ring", "string", "radius", "analysis", "h2o", "c6h12o6", "gas", "bed"):
        assert stem(word) == word


def test_keyword_search_matches_other_forms(retriever: HybridRetriever) -> None:
    hits = retriever.retrieve("functions calling themselves", top_k=1)
    assert hits[0].chunk.source == "recursion.md"
