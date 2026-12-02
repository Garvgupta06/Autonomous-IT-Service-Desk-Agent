from backend.rag.retrieval_base import SearchResult
from backend.rag.service import RetrievalUnavailableError
from src.orchestrator import rag_node as node

HITS = [
    {"text": "VPN error 691: re-enter your new password.", "source": "vpn.md", "chunk_id": "vpn.md#0", "score": 0.03},
    {"text": "Clear saved credentials.", "source": "vpn.md", "chunk_id": "vpn.md#1", "score": 0.02},
    {"text": "Restart the print spooler.", "source": "printer.md", "chunk_id": "printer.md#0", "score": 0.01},
]


def state(msg="VPN error 691"):
    return {"user_id": "u1", "user_message": msg, "conversation_history": [], "detected_intent": "general_question",
            "confidence": 0.9, "response": None, "pending_action": None, "category": "none", "findings": None}


def patch(monkeypatch, hits=HITS, answer="1. Re-enter your password (vpn.md)."):
    calls = {"retrieve": 0, "generate": 0, "results": None}

    def fake_retrieve(query, top_k=3):
        calls["retrieve"] += 1
        if isinstance(hits, Exception):
            raise hits
        return hits

    def fake_generate(query, results):
        calls["generate"] += 1
        calls["results"] = results
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(node, "retrieve", fake_retrieve)
    monkeypatch.setattr(node, "generate_answer", fake_generate)
    return calls


def test_success_returns_answer_with_unique_sources_only_response_key(monkeypatch):
    patch(monkeypatch)
    out = node.rag_node(state())
    assert list(out) == ["response"]                                  # only the existing state key is written
    assert out["response"].startswith("1. Re-enter your password")
    assert out["response"].endswith("Sources: vpn.md, printer.md")    # deduplicated, order kept


def test_generator_receives_search_result_objects(monkeypatch):
    calls = patch(monkeypatch)
    node.rag_node(state())
    first = calls["results"][0]
    assert isinstance(first, SearchResult)
    assert (first.chunk.source, first.chunk.text, first.rank) == ("vpn.md", HITS[0]["text"], 1)
    assert (first.chunk.source_path, first.chunk.chunk_index) == ("vpn.md", 0)


def test_chunk_id_with_folder_is_split_correctly():
    hit = {"text": "x", "source": "vpn.md", "chunk_id": "runbooks/vpn.md#12", "score": 1}
    chunk = node._to_search_results([hit])[0].chunk
    assert (chunk.source_path, chunk.chunk_index, chunk.chunk_id) == ("runbooks/vpn.md", 12, "runbooks/vpn.md#12")


def test_blank_message_asks_for_question_without_searching(monkeypatch):
    calls = patch(monkeypatch)
    assert "tell me" in node.rag_node(state("  "))["response"]
    assert calls["retrieve"] == 0


def test_no_hits_gives_not_found_message_and_skips_generator(monkeypatch):
    calls = patch(monkeypatch, hits=[])
    assert "couldn't find" in node.rag_node(state())["response"]
    assert calls["generate"] == 0


def test_retrieval_unavailable_is_handled(monkeypatch):
    calls = patch(monkeypatch, hits=RetrievalUnavailableError("Ollama down"))
    out = node.rag_node(state())
    assert "unavailable" in out["response"] and calls["generate"] == 0


def test_unexpected_retrieval_error_is_handled(monkeypatch):
    patch(monkeypatch, hits=RuntimeError("boom"))
    assert "went wrong" in node.rag_node(state())["response"]


def test_ollama_connection_message_falls_back_to_evidence(monkeypatch):
    patch(monkeypatch, answer="Could not connect to Ollama: [WinError 10061] refused")
    text = node.rag_node(state())["response"]
    assert "couldn't generate a summary" in text
    assert "VPN error 691" in text and text.endswith("Sources: vpn.md, printer.md")
    assert "WinError" not in text                                    # raw error is not shown to the user


def test_generator_exception_falls_back_to_evidence(monkeypatch):
    patch(monkeypatch, answer=RuntimeError("unexpected"))
    text = node.rag_node(state())["response"]
    assert "couldn't generate a summary" in text and "Sources: vpn.md" in text
