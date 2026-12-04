"""Relevance filtering: BM25 cutoff, semantic cutoff, filtering before RRF,
empty results, and source attribution. No Ollama needed (embeddings are mocked).
"""
import urllib.request

import numpy as np
import pytest

from backend.rag import generator, service
from backend.rag.hybrid import HybridRetriever
from backend.rag.models import Chunk
from backend.rag.retrieval import BM25Retriever, tokenize


def make_chunk(text, source, index=0):
    return Chunk(text, source, source, index, 0, len(text))


class ConceptEmbedder:
    """Words map to fixed 'concept' axes, so cosine scores are predictable."""

    AXES = {"printer": 0, "spooler": 0, "printing": 0, "vpn": 1, "tunnel": 1, "password": 2, "login": 2}

    def __init__(self):
        self.query_calls = 0

    def _vec(self, text):
        v = np.zeros(4, dtype=np.float32)
        for word in text.lower().replace(",", " ").split():
            v[self.AXES.get(word, 3)] += 1
        return v

    def embed_documents(self, texts):
        return np.stack([self._vec(t) for t in texts])

    def embed_query(self, text):
        self.query_calls += 1
        return self._vec(text)


# Many filler chunks keep IDF realistic so BM25 scores are well above zero for rare words.
FILLER = [make_chunk(f"general laptop guidance note number {i}", f"filler{i}.md") for i in range(20)]
PRINTER = make_chunk("printer spooler stuck printer printing jobs stuck", "printer.md")
VPN = make_chunk("vpn tunnel fails vpn tunnel error", "vpn.md")
WEAK = make_chunk("printer mentioned once among many other unrelated words here today", "weak.md")
KB = [PRINTER, VPN, WEAK, *FILLER]


# --------------------------------------------------------------------------- #
# BM25 cutoff (production implementation: backend/rag/retrieval.py)
# --------------------------------------------------------------------------- #
def test_hybrid_uses_production_bm25_from_retrieval_module():
    retriever = HybridRetriever(KB, ConceptEmbedder(), bm25_min_score=1.0)
    assert isinstance(retriever.bm25, BM25Retriever)
    assert retriever.bm25.min_score == 1.0


def test_bm25_cutoff_drops_weak_chunks_and_can_return_empty():
    unfiltered = BM25Retriever(KB).search("printer", top_k=5)
    assert {r.chunk.source for r in unfiltered} == {"printer.md", "weak.md"}
    strong, weak = unfiltered[0].score, unfiltered[1].score
    assert strong > weak

    cutoff = (strong + weak) / 2
    filtered = BM25Retriever(KB, min_score=cutoff).search("printer", top_k=5)
    assert [r.chunk.source for r in filtered] == ["printer.md"]
    assert BM25Retriever(KB, min_score=strong + 1).search("printer") == []


def test_bm25_cutoff_validation_and_default_is_unfiltered():
    with pytest.raises(ValueError):
        BM25Retriever(KB, min_score=-1)
    assert BM25Retriever(KB).min_score is None


def test_bm25_stopwords_do_not_create_matches():
    assert tokenize("how do I reset my password") == ["reset", "password"]
    assert "not" in tokenize("printer not printing")          # kept: "not working" style queries
    assert BM25Retriever(KB).search("how do I do it with my") == []


# --------------------------------------------------------------------------- #
# Semantic cutoff and filtering before RRF
# --------------------------------------------------------------------------- #
def test_semantic_cutoff_is_applied_to_cosine_scores_not_bm25_scores():
    # BM25 cutoff 5.0 would reject every cosine score (<= 1.0) if the scales were mixed.
    retriever = HybridRetriever(KB, ConceptEmbedder(), bm25_min_score=100.0, semantic_min_score=0.5)
    results = retriever.search("login password", top_k=3)        # no BM25 match at all
    assert results == []                                          # no chunk is about passwords
    results = retriever.search("vpn", top_k=3)                    # BM25 below 100, semantic cosine passes 0.5
    assert [r.chunk.source for r in results] == ["vpn.md"]


def test_weak_chunks_are_filtered_before_fusion():
    # Unfiltered RRF ranks every candidate, so the weak chunk is cited too.
    unfiltered = HybridRetriever(KB, ConceptEmbedder()).search("printer", top_k=5)
    assert "weak.md" in {r.chunk.source for r in unfiltered}

    strong, weak = (r.score for r in BM25Retriever(KB).search("printer"))
    filtered = HybridRetriever(
        KB, ConceptEmbedder(), bm25_min_score=(strong + weak) / 2, semantic_min_score=0.9,
    ).search("printer", top_k=5)
    assert [r.chunk.source for r in filtered] == ["printer.md"]
    assert filtered[0].rank == 1


def test_keyword_gate_blocks_semantic_only_hits_and_skips_embedding_call():
    embedder = ConceptEmbedder()
    gated = HybridRetriever(KB, embedder, bm25_min_score=1.0, keyword_gate=True)
    assert gated.search("tunnel tunnel connection", top_k=3)[0].chunk.source == "vpn.md"
    calls = embedder.query_calls
    assert gated.search("login problems", top_k=3) == []           # semantic-only would find nothing relevant anyway
    assert gated.search("cafeteria menu", top_k=3) == []
    assert embedder.query_calls == calls                             # no Ollama call when BM25 found nothing

    # Without the gate, unfiltered semantic search always returns its nearest chunks.
    ungated = HybridRetriever(KB, ConceptEmbedder(), bm25_min_score=1.0)
    assert ungated.search("cafeteria menu", top_k=3) != []


def test_hybrid_returns_empty_list_when_nothing_passes():
    retriever = HybridRetriever(KB, ConceptEmbedder(), bm25_min_score=50.0, semantic_min_score=0.99)
    assert retriever.search("password reset", top_k=3) == []          # best cosine ~0.7 < 0.99, no BM25 match
    assert retriever.search("   ", top_k=3) == []


def test_defaults_keep_previous_unfiltered_behaviour():
    retriever = HybridRetriever(KB, ConceptEmbedder())
    assert (retriever.bm25_min_score, retriever.semantic_min_score, retriever.keyword_gate) == (None, None, False)
    assert len(retriever.search("printer", top_k=3)) == 3


# --------------------------------------------------------------------------- #
# Central configuration in service.py
# --------------------------------------------------------------------------- #
def test_service_options_turn_keyword_gate_on_until_semantic_cutoff_is_set(monkeypatch):
    monkeypatch.setattr(service, "BM25_MIN_SCORE", 5.0)
    monkeypatch.setattr(service, "SEMANTIC_MIN_SCORE", None)
    assert service.retriever_options() == {"bm25_min_score": 5.0, "semantic_min_score": None, "keyword_gate": True}
    monkeypatch.setattr(service, "SEMANTIC_MIN_SCORE", 0.6)
    assert service.retriever_options()["keyword_gate"] is False


@pytest.mark.parametrize("raw, expected", [(None, 5.0), ("", 5.0), ("6.5", 6.5), ("off", None), ("None", None), ("bad", 5.0)])
def test_threshold_environment_override(monkeypatch, raw, expected):
    if raw is None:
        monkeypatch.delenv("RAG_TEST_CUTOFF", raising=False)
    else:
        monkeypatch.setenv("RAG_TEST_CUTOFF", raw)
    assert service._env_threshold("RAG_TEST_CUTOFF", 5.0) == expected


def test_service_passes_configured_cutoffs_to_the_retriever(monkeypatch, tmp_path):
    seen = {}

    class RecordingHybrid:
        def __init__(self, chunks, embedder, **options):
            seen.update(options)

        def search(self, query, top_k=5):
            return []

    (tmp_path / "a.md").write_text("printer guide", encoding="utf-8")
    monkeypatch.setattr(service, "KNOWLEDGE_BASE", tmp_path)
    monkeypatch.setattr(service, "OllamaEmbedder", lambda *a, **k: ConceptEmbedder())
    monkeypatch.setattr(service, "HybridRetriever", RecordingHybrid)
    service.reset_retriever()
    try:
        assert service.retrieve("printer") == []                  # empty result passes straight through
    finally:
        service.reset_retriever()
    assert seen == service.retriever_options()


# --------------------------------------------------------------------------- #
# Empty-result handling in the generator: no model call, no citation
# --------------------------------------------------------------------------- #
def test_generator_does_not_call_model_or_cite_sources_without_results(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("the model must not be called without evidence")

    monkeypatch.setattr(urllib.request, "urlopen", fail)
    answer = generator.generate_answer("what is the weather tomorrow", [])
    assert answer == generator.NO_RESULTS_MESSAGE
    assert "couldn't find" in answer and "Source" not in answer and ".md" not in answer
