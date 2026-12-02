"""LangGraph node: answer general IT questions from the knowledge base (RAG).

Replaces ``rag_stub``. Flow: retrieve chunks -> generate an evidence-grounded
answer -> return it in ``state["response"]`` together with the source filenames.
The node never raises into the graph; every failure becomes a user-readable message.
"""
from __future__ import annotations

import logging

from backend.rag.generator import generate_answer
from backend.rag.models import Chunk
from backend.rag.retrieval_base import SearchResult
from backend.rag.service import RetrievalUnavailableError, retrieve
from src.state import AgentState

logger = logging.getLogger(__name__)

TOP_K = 3
EXCERPT_CHARS = 500

# generate_answer() reports Ollama problems by *returning* these sentences, not by raising.
_GENERATOR_FAILURES = (
    "Could not connect to Ollama",
    "Ollama API error",
    "Could not parse the Ollama response",
    "The model returned an empty answer",
)


def _to_search_results(hits: list[dict]) -> list[SearchResult]:
    """Adapt retrieve() dicts to the SearchResult objects generate_answer() expects."""
    results: list[SearchResult] = []
    for rank, hit in enumerate(hits, start=1):
        source_path, _, index = hit["chunk_id"].rpartition("#")
        chunk = Chunk(
            text=hit["text"],
            source=hit["source"],
            source_path=source_path or hit["source"],
            chunk_index=int(index) if index.isdigit() else 0,
            start_char=0,
            end_char=len(hit["text"]),
        )
        results.append(SearchResult(chunk, float(hit["score"]), rank))
    return results


def _sources_line(hits: list[dict]) -> str:
    unique = list(dict.fromkeys(hit["source"] for hit in hits))   # keeps order, drops duplicates
    return "Sources: " + ", ".join(unique)


def rag_node(state: AgentState) -> dict:
    """Answer ``state["user_message"]`` from the knowledge base; returns {"response": ...}."""
    query = (state.get("user_message") or "").strip()
    if not query:
        return {"response": "Please tell me what IT problem or question you have."}

    try:
        hits = retrieve(query, top_k=TOP_K)
    except RetrievalUnavailableError as exc:
        logger.warning("RAG retrieval unavailable: %s", exc)
        return {"response": "I can't search the knowledge base right now (the search service is unavailable). "
                            "Please try again shortly or contact IT support."}
    except Exception:
        logger.exception("Unexpected RAG retrieval failure")
        return {"response": "Something went wrong while searching the knowledge base. "
                            "Please try again or contact IT support."}

    if not hits:
        return {"response": "I couldn't find relevant information in the knowledge base for that. "
                            "Please contact IT support or rephrase your question."}

    try:
        answer = generate_answer(query, _to_search_results(hits))
    except Exception:
        logger.exception("Unexpected failure in generate_answer")
        answer = ""

    if not answer or answer.startswith(_GENERATOR_FAILURES):
        logger.warning("Generator unavailable (%r); returning raw evidence", answer[:80])
        excerpt = hits[0]["text"][:EXCERPT_CHARS].strip()
        return {"response": "I found relevant runbook content, but couldn't generate a summary "
                            "(the language model is unavailable). Closest match:\n\n"
                            f"{excerpt}\n\n{_sources_line(hits)}"}

    return {"response": f"{answer.strip()}\n\n{_sources_line(hits)}"}
