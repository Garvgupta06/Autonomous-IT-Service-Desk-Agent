"""BM25-based retrieval for the IT Service Desk Agent.

This is the BM25 implementation used in production: ``hybrid.HybridRetriever``
imports ``BM25Retriever`` from this module. (``bm25.py`` is a separate,
independently tested implementation and is not used by the hybrid retriever.)

Relevance filtering: ``min_score`` drops chunks whose BM25 score is below an
absolute cutoff, so a query with no real match returns ``[]`` instead of weak,
unrelated chunks. BM25 scores depend on the corpus, so the cutoff must be
re-tuned whenever runbooks are added, removed or split
(see ``backend/rag/evaluate_retrieval.py``).
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass

from backend.rag.bm25 import STOPWORDS as _BASE_STOPWORDS
from backend.rag.models import Chunk


@dataclass(frozen=True)
class RetrievalResult:
    """A retrieved chunk with its relevance score."""

    chunk: Chunk
    score: float


# Function words that carry no topic. Without them, question phrasing such as
# "how do I ... my ..." scored highly against any runbook that also contains
# "how", "do", "I" and "my" (measured on the evaluation set). "not" is kept on
# purpose because users write "not working", "not printing", "not detected".
STOPWORDS: frozenset[str] = _BASE_STOPWORDS | frozenset(
    "am can could did do does doing me please very would".split()
)


def tokenize(text: str, remove_stopwords: bool = True) -> list[str]:
    """Convert text into lowercase word tokens, dropping stopwords by default."""
    tokens = re.findall(r"\b[a-zA-Z0-9_]+\b", text.lower())
    if remove_stopwords:
        tokens = [token for token in tokens if token not in STOPWORDS]
    return tokens


class BM25Retriever:
    """Retrieve relevant document chunks using the BM25 ranking algorithm."""

    def __init__(
        self,
        chunks: Sequence[Chunk],
        *,
        k1: float = 1.5,
        b: float = 0.75,
        min_score: float | None = None,
    ) -> None:
        if k1 <= 0:
            raise ValueError("k1 must be greater than zero.")
        if not 0 <= b <= 1:
            raise ValueError("b must be between zero and one.")
        if min_score is not None and min_score < 0:
            raise ValueError("min_score must not be negative.")

        self.chunks = list(chunks)
        self.k1 = k1
        self.b = b
        self.min_score = min_score

        self._tokens = [tokenize(chunk.text) for chunk in self.chunks]
        self._lengths = [len(tokens) for tokens in self._tokens]
        self._avg_length = (
            sum(self._lengths) / len(self._lengths)
            if self._lengths
            else 0.0
        )

        self._document_frequency: dict[str, int] = {}

        for tokens in self._tokens:
            for term in set(tokens):
                self._document_frequency[term] = (
                    self._document_frequency.get(term, 0) + 1
                )

    def search(
        self,
        query: str,
        *,
        top_k: int = 5,
    ) -> list[RetrievalResult]:
        """Return the highest-scoring chunks for a query.

        Only chunks with a positive score that is also at least ``min_score``
        (when set) are returned, so the result may be empty.
        """
        if top_k < 1:
            raise ValueError("top_k must be at least one.")

        query_terms = set(tokenize(query))

        if not query_terms or not self.chunks:
            return []

        document_count = len(self.chunks)
        results: list[RetrievalResult] = []

        for index, chunk in enumerate(self.chunks):
            document_tokens = self._tokens[index]
            document_length = self._lengths[index]

            if document_length == 0:
                continue

            term_counts: dict[str, int] = {}
            for term in document_tokens:
                term_counts[term] = term_counts.get(term, 0) + 1

            score = 0.0

            for term in query_terms:
                frequency = term_counts.get(term, 0)

                if frequency == 0:
                    continue

                df = self._document_frequency.get(term, 0)

                # BM25 inverse document frequency.
                idf = math.log(1 + (document_count - df + 0.5) / (df + 0.5))

                length_normalization = (
                    1 - self.b
                    + self.b * document_length / self._avg_length
                ) if self._avg_length else 1.0

                denominator = frequency + self.k1 * length_normalization

                score += idf * (
                    frequency * (self.k1 + 1) / denominator
                )

            if score > 0 and (self.min_score is None or score >= self.min_score):
                results.append(RetrievalResult(chunk=chunk, score=score))

        # Stable sort: equal scores keep original chunk order (deterministic).
        results.sort(key=lambda result: result.score, reverse=True)
        return results[:top_k]

