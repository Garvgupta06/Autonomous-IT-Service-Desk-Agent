"""Automatic escalation: if an approved fix did not solve the problem, raise a Jira ticket.

Off by default. Turn it on with AUTO_ESCALATE=1 in .env.
This module never raises: a Jira problem must not break the chat answer.
"""
import os

from src.jira.client import create_issue


def enabled() -> bool:
    return os.environ.get("AUTO_ESCALATE") == "1"


def still_broken(after: list[dict]) -> bool:
    """True if the re-scan still shows a warning or a problem."""
    return any(f.get("severity") in ("warn", "bad") for f in after)


def escalate(user_id: str, fix_id: str, before: list[dict], after: list[dict],
             rows: list[dict], reason: str) -> str | None:
    """Create a Jira ticket with the findings attached. Returns the ticket key, or None."""
    lines = [f"Created automatically by the desk agent. {reason}",
             f"Fix tried: {fix_id}", "", "Before vs after:"]
    for r in rows:
        lines.append(f"- {r['check']}: {r['before']} -> {r['after']} ({r['result']})")
    if not rows:
        lines += [f"- {f['check']}: {f['summary']}" for f in (after or before)]
    try:
        issue = create_issue(f"Auto-escalated: {fix_id} did not resolve the issue",
                             "\n".join(lines), user_id.replace(" ", "_"),
                             ["desk-agent", "auto-escalated"])
        return issue["key"]
    except Exception as exc:
        print("AUTO-ESCALATE failed:", exc)
        return None
