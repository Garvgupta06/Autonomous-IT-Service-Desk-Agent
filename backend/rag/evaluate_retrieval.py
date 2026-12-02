"""Evaluate retrieval against the evaluation set and inspect real scores.

Run from the repository root:

    python -m backend.rag.evaluate_retrieval --mode bm25       # no Ollama needed
    python -m backend.rag.evaluate_retrieval --mode semantic   # needs Ollama + nomic-embed-text
    python -m backend.rag.evaluate_retrieval --mode hybrid     # needs Ollama; uses service.py cutoffs

Modes
-----
bm25      Production BM25 (backend/rag/retrieval.py) over the real runbooks.
          Prints every question's top scores, checks it with the configured
          BM25 cutoff, and sweeps cutoffs to show which values pass the set.
semantic  Raw cosine similarities (no cutoff) from the real embedding model.
          Prints the best score per question and the gap between supported
          and unsupported questions, which is how SEMANTIC_MIN_SCORE should
          be chosen. Nothing is guessed: if the scores do not separate, it says so.
hybrid    The exact retriever the agent uses (service.build_hybrid_retriever)
          with the configured cutoffs; checks every question end to end.

Exit code is 1 if any question fails in bm25 or hybrid mode.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from backend.rag import service
from backend.rag.chunking import chunk_documents
from backend.rag.ingestion import ingest_directory
from backend.rag.models import Chunk
from backend.rag.retrieval import BM25Retriever

EVAL_FILE = service.ROOT / "data" / "knowledge_base" / "evaluation" / "retrieval_eval.json"
TOP_K = 3   # same as src/orchestrator/rag_node.py


@dataclass
class EvalQuestion:
    id: str
    question: str
    expected_sources: list[str]
    forbidden_prefixes: list[str] = field(default_factory=list)

    @property
    def expects_empty(self) -> bool:
        return not self.expected_sources


def load_questions(path: Path = EVAL_FILE) -> list[EvalQuestion]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [EvalQuestion(q["id"], q["question"], list(q["expected_sources"]), list(q.get("forbidden_prefixes", [])))
            for q in data["questions"]]


def load_chunks(kb: Path = service.KNOWLEDGE_BASE, exclude: set[str] | None = None) -> list[Chunk]:
    documents = [d for d in ingest_directory(kb).documents if d.source not in (exclude or set())]
    return chunk_documents(documents)


def check(question: EvalQuestion, sources: list[str]) -> tuple[bool, str]:
    """Return (passed, reason) for the ranked list of returned source files."""
    if question.expects_empty:
        return (not sources, "ok" if not sources else f"expected no result, got {sources[0]}")
    if not sources:
        return False, "no result returned"
    if sources[0] not in question.expected_sources:
        return False, f"top source {sources[0]} not in {question.expected_sources}"
    bad = [s for s in sources if any(s.startswith(p) for p in question.forbidden_prefixes)]
    if bad:
        return False, f"forbidden source returned: {bad[0]}"
    return True, "ok"


def _fmt(results) -> str:
    return "; ".join(f"{r.chunk.source}#{r.chunk.chunk_index} {r.score:.3f}" for r in results) or "(none)"


# --------------------------------------------------------------------------- #
def run_bm25(questions, chunks, cutoff: float | None) -> int:
    raw = BM25Retriever(chunks)                      # no cutoff: to see the real scores
    print(f"BM25 (production retrieval.py) over {len(chunks)} chunks; cutoff = {cutoff}\n")
    failures = 0
    best: dict[str, float] = {}
    for q in questions:
        results = raw.search(q.question, top_k=5)
        best[q.id] = results[0].score if results else 0.0
        kept = [r for r in results if cutoff is None or r.score >= cutoff][:TOP_K]
        ok, why = check(q, [r.chunk.source for r in kept])
        failures += not ok
        print(f"[{'PASS' if ok else 'FAIL'}] {q.id:12s} {q.question!r}\n       raw: {_fmt(results)}\n       {why}")

    # Sweep: which cutoffs make the whole set pass?
    print("\nCutoff sweep (questions passing out of %d):" % len(questions))
    passing = []
    for step in range(0, 41):
        t = step * 0.25
        n = 0
        for q in questions:
            results = [r for r in raw.search(q.question, top_k=10) if r.score >= t][:TOP_K]
            n += check(q, [r.chunk.source for r in results])[0]
        if n == len(questions):
            passing.append(t)
        print(f"  {t:5.2f}: {n}")
    unsupported = [best[q.id] for q in questions if q.expects_empty]
    supported = [best[q.id] for q in questions if not q.expects_empty]
    print(f"\nHighest top-1 score among unsupported questions: {max(unsupported, default=0):.3f}")
    print(f"Lowest top-1 score among supported questions:    {min(supported, default=0):.3f}")
    if passing:
        print(f"Cutoffs where every question passes: {passing[0]:.2f} .. {passing[-1]:.2f}")
    else:
        print("No single cutoff passes every question.")
    print(f"\n{len(questions) - failures}/{len(questions)} passed with cutoff {cutoff}")
    return failures


def run_semantic(questions, chunks) -> int:
    from backend.rag.embedder import OllamaEmbedder
    from backend.rag.semantic import SemanticRetriever

    print(f"Embedding {len(chunks)} chunks with {service.EMBEDDING_MODEL} (this calls Ollama)...")
    retriever = SemanticRetriever(chunks, OllamaEmbedder(model=service.EMBEDDING_MODEL), min_score=None)
    supported_ok, supported_wrong, unsupported = [], [], []
    for q in questions:
        results = retriever.search(q.question, top_k=TOP_K)
        top = results[0].score if results else 0.0
        if q.expects_empty:
            unsupported.append(top)
            tag = "UNSUPPORTED"
        elif results and results[0].chunk.source in q.expected_sources:
            supported_ok.append(top)
            tag = "correct-top"
        else:
            supported_wrong.append(top)
            tag = "WRONG-TOP"
        print(f"{tag:11s} {q.id:12s} {q.question!r}\n            {_fmt(results)}")

    hi_unsupported = max(unsupported, default=0.0)
    lo_supported = min(supported_ok, default=0.0)
    print(f"\nTop-1 cosine, supported & correct : min {lo_supported:.3f}, max {max(supported_ok, default=0):.3f}")
    print(f"Top-1 cosine, unsupported         : min {min(unsupported, default=0):.3f}, max {hi_unsupported:.3f}")
    if supported_wrong:
        print(f"Supported questions whose semantic top-1 is the wrong file: {len(supported_wrong)}")
    if lo_supported > hi_unsupported:
        mid = (lo_supported + hi_unsupported) / 2
        print(f"\nScores separate. Suggested SEMANTIC_MIN_SCORE = {mid:.3f} "
              f"(midpoint of {hi_unsupported:.3f} and {lo_supported:.3f}).")
        print(f"Try it:  $env:RAG_SEMANTIC_MIN_SCORE = '{mid:.3f}'; python -m backend.rag.evaluate_retrieval --mode hybrid")
        print("If hybrid passes, set DEFAULT_SEMANTIC_MIN_SCORE in backend/rag/service.py to that value.")
    else:
        print("\nScores do NOT separate supported from unsupported questions: no semantic cutoff can "
              "reject all unsupported questions without losing supported ones. Keep "
              "DEFAULT_SEMANTIC_MIN_SCORE = None (keyword gate on).")
    return 0


def run_hybrid(questions, chunks) -> int:
    from backend.rag.embedder import OllamaEmbedder

    opts = service.retriever_options()
    print(f"Hybrid retriever with {opts} over {len(chunks)} chunks (this calls Ollama)...\n")
    retriever = service.build_hybrid_retriever(chunks, OllamaEmbedder(model=service.EMBEDDING_MODEL))
    failures = 0
    for q in questions:
        results = retriever.search(q.question, top_k=TOP_K)
        ok, why = check(q, [r.chunk.source for r in results])
        failures += not ok
        print(f"[{'PASS' if ok else 'FAIL'}] {q.id:12s} {q.question!r}\n       {_fmt(results)}\n       {why}")
    print(f"\n{len(questions) - failures}/{len(questions)} passed")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mode", choices=("bm25", "semantic", "hybrid"), default="bm25")
    parser.add_argument("--kb", type=Path, default=service.KNOWLEDGE_BASE, help="knowledge-base folder")
    parser.add_argument("--eval-file", type=Path, default=EVAL_FILE)
    parser.add_argument("--exclude", action="append", default=[], help="file name to leave out (repeatable)")
    parser.add_argument("--bm25-cutoff", type=float, default=service.BM25_MIN_SCORE,
                        help="BM25 cutoff to check in bm25 mode (default: service.BM25_MIN_SCORE)")
    args = parser.parse_args(argv)

    questions = load_questions(args.eval_file)
    chunks = load_chunks(args.kb, set(args.exclude))
    if args.mode == "bm25":
        failures = run_bm25(questions, chunks, args.bm25_cutoff)
    elif args.mode == "semantic":
        failures = run_semantic(questions, chunks)
    else:
        failures = run_hybrid(questions, chunks)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
