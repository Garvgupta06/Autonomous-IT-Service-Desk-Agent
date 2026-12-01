"""Keeps runbook sources off scan-based answers unless the runbook really matches.

Search always returns its top chunks, even when nothing matches, and the hybrid
score only reflects rank. So before a runbook is quoted or cited next to a scan
result, the chunk must contain at least MIN_HITS distinct words for the problem
category. No match means no excerpt and no "Sources" line: the answer then rests
on the scan alone.
"""

CATEGORY_WORDS = {
    "performance": ("slow", "freez", "unresponsive", "cpu", "memory", "performance"),
    "storage":     ("disk space", "free space", "storage", "low disk", "full"),
    "network":     ("wi-fi", "wifi", "dns", "internet", "network"),
    "device":      ("bluetooth", "audio", "webcam", "camera", "printer", "device manager"),
    "drivers":     ("driver",),
}
MIN_HITS = 2


def relevant_chunks(chunks: list[dict], category: str | None) -> list[dict]:
    words = CATEGORY_WORDS.get(category or "")
    if not words:                       # "general" or unknown: no way to judge, quote nothing
        return []
    keep = []
    for chunk in chunks:
        text = chunk["text"].lower()
        if sum(w in text for w in words) >= MIN_HITS:
            keep.append(chunk)
    return keep
