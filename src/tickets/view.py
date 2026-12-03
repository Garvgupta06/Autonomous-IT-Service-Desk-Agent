"""Decides which Jira tickets a user may see, and turns Jira issues into the rows the UI shows."""
import re

HIDDEN_LABELS = {"desk-agent", "auto-escalated"}
_PRIORITY = {"highest": "High", "high": "High", "medium": "Medium", "low": "Low", "lowest": "Low"}


def jql_quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def search_for(role: str, user_id: str, project: str) -> str:
    """Admins see every ticket in the project. Everyone else sees only tickets labelled with their own id."""
    base = f"project = {jql_quote(project)}"
    if role == "it_admin":
        return base + " ORDER BY created DESC"
    label = "requester-" + user_id.replace(" ", "_")
    return f"{base} AND labels = {jql_quote(label)} ORDER BY created DESC"


def to_ui_ticket(issue: dict) -> dict:
    labels = issue.get("labels", [])
    requester = next((l[len("requester-"):] for l in labels if l.startswith("requester-")), "")
    category = next((l for l in labels if l not in HIDDEN_LABELS and not l.startswith("requester-")), "")
    text = issue.get("description", "")
    m = re.search(r"^Priority:[ \t]*(\S.*)$", text, re.M)
    priority = _PRIORITY.get((m.group(1) if m else issue.get("priority") or "").strip().lower(), "Medium")
    body = "\n".join(l for l in text.split("\n")
                     if not re.match(r"(Requested by|Category|Priority):", l)).strip()
    return {
        "id": issue["key"],
        "title": issue["summary"],
        "category": category.replace("_", " ") or "General",
        "priority": priority,
        "status": issue["status"],
        "created": issue["created"],
        "description": body or "(no description)",
        "requester": requester,
    }