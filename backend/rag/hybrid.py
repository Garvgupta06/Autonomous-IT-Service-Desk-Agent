"""Hybrid retrieval combining BM25 keyword search and semantic search.

Relevance filtering happens *before* Reciprocal Rank Fusion (RRF), because the
fused score depends only on ranks: after fusion a weak top hit looks exactly
like a strong one.

* ``bm25_min_score`` is an absolute BM25 cutoff applied to BM25 scores only.
* ``semantic_min_score`` is a cosine-similarity cutoff applied to semantic
  scores only. The two scales are never mixed.
* ``keyword_gate=True`` means only chunks that passed the BM25 cutoff can be
  returned; semantic similarity then only re-orders them. Use it while no
  measured ``semantic_min_score`` is available, because unfiltered semantic
  search always returns its nearest chunks, even for unrelated questions.

If nothing passes the filters, ``search`` returns ``[]``. With all filters left
at their defaults, behaviour is the same as before filtering was added.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence

from .embedder import Embedder
from .models import Chunk
from .retrieval import BM25Retriever
from .retrieval_base import SearchResult
from .semantic import SemanticRetriever


class HybridRetriever:
    """Combine keyword and semantic rankings using Reciprocal Rank Fusion."""

    def __init__(
        self,
        chunks: Sequence[Chunk],
        embedder: Embedder,
        *,
        rrf_k: int = 60,
        semantic_min_score: float | None = None,
        bm25_min_score: float | None = None,
        keyword_gate: bool = False,
    ) -> None:
        if rrf_k <= 0:
            raise ValueError("rrf_k must be positive")

        self.chunks = list(chunks)
        self.rrf_k = rrf_k
        self.bm25_min_score = bm25_min_score
        self.semantic_min_score = semantic_min_score
        self.keyword_gate = keyword_gate
        self.bm25 = BM25Retriever(self.chunks, min_score=bm25_min_score)
        self.semantic = SemanticRetriever(
            self.chunks,
            embedder,
            min_score=semantic_min_score,
        )

    def search(
        self,
        query: str,
        top_k: int = 5,
    ) -> list[SearchResult]:
        """Return results ranked using both retrieval methods.

        Returns ``[]`` when neither retriever has a result that passes its own
        relevance cutoff.
        """

        if top_k <= 0:
            raise ValueError("top_k must be positive")

        if not query.strip() or not self.chunks:
            return []

        # Retrieve a wider candidate set before combining rankings.
        candidate_k = min(len(self.chunks), max(top_k * 3, 10))

        # 1. Each retriever applies its own cutoff to its own score scale.
        keyword_results = self.bm25.search(
            query,
            top_k=candidate_k,
        )

        if self.keyword_gate and not keyword_results:
            return []           # nothing relevant by keywords: skip the embedding call

        semantic_results = self.semantic.search(
            query,
            top_k=candidate_k,
        )

        if self.keyword_gate:
            allowed = {result.chunk.chunk_id for result in keyword_results}
            semantic_results = [
                result for result in semantic_results
                if result.chunk.chunk_id in allowed
            ]

        if not keyword_results and not semantic_results:
            return []

        # 2. Fuse only the filtered rankings.
        fused_scores: dict[str, float] = defaultdict(float)
        chunks_by_id: dict[str, Chunk] = {}

        for results in (keyword_results, semantic_results):
            for rank, result in enumerate(results, start=1):
                chunk_id = result.chunk.chunk_id
                chunks_by_id[chunk_id] = result.chunk
                fused_scores[chunk_id] += 1.0 / (
                    self.rrf_k + rank
                )

        ordered_ids = sorted(
            fused_scores,
            key=lambda chunk_id: (
                -fused_scores[chunk_id],
                chunk_id,
            ),
        )

        return [
            SearchResult(
                chunk=chunks_by_id[chunk_id],
                score=fused_scores[chunk_id],
                rank=rank,
            )
            for rank, chunk_id in enumerate(
                ordered_ids[:top_k],
                start=1,
            )
        ]
