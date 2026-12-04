"""Tests over the real runbooks in data/knowledge_base/raw (no Ollama needed).

* Runbook structure and safety rules.
* The evaluation set (data/knowledge_base/evaluation/retrieval_eval.json)
  through the production BM25 with the cutoff configured in service.py.
* The full service.retrieve() path (real ingestion, chunking and
  HybridRetriever with the service.py cutoffs) with a mocked embedder, checking
  source attribution. The live-Ollama checks are in evaluate_retrieval.py
  (--mode semantic / --mode hybrid) and test_ollama_connection.py.
"""
import re
import zlib

import numpy as np
import pytest

from backend.rag import service
from backend.rag.evaluate_retrieval import EVAL_FILE, check, load_chunks, load_questions
from backend.rag.retrieval import BM25Retriever, tokenize

RAW = service.KNOWLEDGE_BASE
NEW_RUNBOOKS = [
    "slow_laptop_performance.md",
    "low_disk_space.md",
    "wifi_and_internet_problems.md",
    "device_not_working.md",
    "driver_updates.md",
    "account_unlock_and_access.md",
]
WINDOWS_UPDATE_PARTS = [
    "windows_update_diagnosis_and_error_codes.md",
    "windows_update_repair_and_cache_reset.md",
    "windows_update_powershell_and_logs.md",
    "windows_update_escalation_safety_references.md",
]
QUESTIONS = load_questions(EVAL_FILE)
# Evaluate with the original Windows Update file present (current state) and
# without it (proposed state after it is moved out of raw/).
CORPORA = {"current": set(), "without_original_update_file": {"windows_update_failure.txt"}}


# --------------------------------------------------------------------------- #
# Runbook content
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("name", NEW_RUNBOOKS)
def test_new_runbooks_follow_the_vpn_structure(name):
    text = (RAW / name).read_text(encoding="utf-8")
    assert text.startswith("# ")
    assert "**Category:**" in text
    for heading in ("Symptoms", "Safety", "Escalation"):
        assert re.search(rf"^## .*{heading}", text, re.M), f"{name}: missing {heading} section"
    assert re.search(r"^## Source$", text, re.M)
    assert "not an official Microsoft document" in text      # no invented official source claims

    # Every numbered list has at most seven steps.
    for section in re.split(r"^## ", text, flags=re.M):
        steps = re.findall(r"^(\d+)\. ", section, re.M)
        assert len(steps) <= 7, f"{name}: section with {len(steps)} steps"


@pytest.mark.parametrize("name", NEW_RUNBOOKS + WINDOWS_UPDATE_PARTS)
def test_runbooks_have_no_template_text_or_unsafe_advice(name):
    text = (RAW / name).read_text(encoding="utf-8")
    assert "Update Field" not in text
    assert "Table of Contents" not in text
    assert "as above" not in text.lower()                      # chunks must stand alone
    lowered = text.lower()
    for unsafe in ("edit the registry", "disable antivirus", "disable windows defender", "regedit"):
        for match in re.finditer(re.escape(unsafe), lowered):
            line = lowered[lowered.rfind("\n", 0, match.start()) + 1: lowered.find("\n", match.start())]
            assert re.search(r"\b(do not|don't|never|not)\b", line), f"{name}: unsafe advice: {line!r}"


def test_firmware_is_advice_only_and_agent_actions_are_named():
    drivers = (RAW / "driver_updates.md").read_text(encoding="utf-8")
    assert "never installs firmware" in drivers
    assert "install up to three driver updates from Windows Update" in drivers
    assert "delete temporary files older than one day" in (RAW / "low_disk_space.md").read_text(encoding="utf-8")
    assert "flush the DNS cache" in (RAW / "wifi_and_internet_problems.md").read_text(encoding="utf-8")
    assert "enable a disabled device" in (RAW / "device_not_working.md").read_text(encoding="utf-8")


def test_windows_update_split_keeps_microsoft_references():
    combined = "\n".join((RAW / n).read_text(encoding="utf-8") for n in WINDOWS_UPDATE_PARTS)
    for url in (
        "https://learn.microsoft.com/troubleshoot/windows-client/installing-updates-features-roles/troubleshoot-windows-update-issues",
        "https://learn.microsoft.com/windows/deployment/update/windows-update-error-reference",
        "https://learn.microsoft.com/windows-hardware/manufacture/desktop/repair-a-windows-image",
        "https://learn.microsoft.com/powershell/module/windowsupdate/get-windowsupdatelog",
        "https://www.catalog.update.microsoft.com/",
    ):
        assert url in combined
    for command in ("DISM /Online /Cleanup-Image /RestoreHealth", "sfc /scannow", "net stop wuauserv",
                    "Get-WindowsUpdateLog", "wusa.exe", "netsh winhttp show proxy"):
        assert command in combined
    assert "Never delete the SoftwareDistribution or catroot2 folders" in combined


# --------------------------------------------------------------------------- #
# Evaluation set through production BM25 with the configured cutoff
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="module", params=list(CORPORA), ids=list(CORPORA))
def bm25(request):
    return BM25Retriever(load_chunks(RAW, CORPORA[request.param]), min_score=service.DEFAULT_BM25_MIN_SCORE)


@pytest.mark.parametrize("question", QUESTIONS, ids=[q.id for q in QUESTIONS])
def test_evaluation_set_with_production_bm25_cutoff(bm25, question):
    sources = [r.chunk.source for r in bm25.search(question.question, top_k=3)]
    ok, why = check(question, sources)
    assert ok, f"{question.question!r}: {why} (got {sources})"


def test_bm25_cutoff_has_margin_on_both_sides():
    """The cutoff sits clearly between unsupported and supported top scores."""
    cutoff = service.DEFAULT_BM25_MIN_SCORE
    for exclude in CORPORA.values():
        raw = BM25Retriever(load_chunks(RAW, exclude))
        top = {q.id: (raw.search(q.question, top_k=1) or [None])[0] for q in QUESTIONS}
        unsupported = max((top[q.id].score for q in QUESTIONS if q.expects_empty and top[q.id]), default=0.0)
        supported = min(top[q.id].score for q in QUESTIONS if not q.expects_empty)
        assert unsupported + 0.5 <= cutoff <= supported - 0.5


# --------------------------------------------------------------------------- #
# Full service path over the real runbooks, mocked embeddings
# --------------------------------------------------------------------------- #
class HashingEmbedder:
    """Deterministic bag-of-words embedding; stands in for Ollama in tests."""

    DIM = 256

    def __init__(self, *args, **kwargs):
        pass

    def _vec(self, text):
        v = np.zeros(self.DIM, dtype=np.float32)
        for token in tokenize(text):
            v[zlib.crc32(token.encode()) % self.DIM] += 1
        return v

    def embed_documents(self, texts):
        return np.stack([self._vec(t) for t in texts])

    def embed_query(self, text):
        return self._vec(text)


@pytest.fixture(scope="module")
def real_service():
    mp = pytest.MonkeyPatch()
    mp.setattr(service, "OllamaEmbedder", HashingEmbedder)
    mp.setattr(service, "BM25_MIN_SCORE", service.DEFAULT_BM25_MIN_SCORE)
    mp.setattr(service, "SEMANTIC_MIN_SCORE", None)            # production default until measured
    service.reset_retriever()
    yield service
    service.reset_retriever()
    mp.undo()


@pytest.mark.parametrize("question", QUESTIONS, ids=[q.id for q in QUESTIONS])
def test_service_retrieve_over_real_runbooks(real_service, question):
    hits = real_service.retrieve(question.question, top_k=3)
    ok, why = check(question, [h["source"] for h in hits])
    assert ok, f"{question.question!r}: {why}"


def test_service_source_attribution_matches_the_real_files(real_service):
    for question in QUESTIONS:
        for hit in real_service.retrieve(question.question, top_k=3):
            path, _, index = hit["chunk_id"].rpartition("#")
            assert path == hit["source"] and index.isdigit()
            file_text = (RAW / hit["source"]).read_text(encoding="utf-8").replace("\r\n", "\n")
            assert hit["text"] in file_text                     # cited text really comes from that file


@pytest.mark.parametrize("query, expected", [
    ("my laptop is very slow", "slow_laptop_performance.md"),
    ("VPN won't connect", "vpn_connection_issues.md"),
    ("bluetooth not working", "device_not_working.md"),
    ("printer not printing", "device_not_working.md"),
    ("check my drivers", "driver_updates.md"),
    ("how do I reset my password", "account_unlock_and_access.md"),
    ("disk full free space", "low_disk_space.md"),
])
def test_demo_questions_cite_the_right_runbook(real_service, query, expected):
    hits = real_service.retrieve(query, top_k=3)
    assert hits and hits[0]["source"] == expected
    if expected == "low_disk_space.md":
        assert not any(h["source"].startswith("windows_update") for h in hits)
