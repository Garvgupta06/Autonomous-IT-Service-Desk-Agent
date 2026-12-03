import os
import requests
from dotenv import load_dotenv

load_dotenv()

BASE_URL = os.getenv("JIRA_BASE_URL", "").rstrip("/")
AUTH = (os.getenv("JIRA_EMAIL", ""), os.getenv("JIRA_API_TOKEN", ""))
HEADERS = {"Accept": "application/json", "Content-Type": "application/json"}


class JiraError(Exception):
    pass


def _request(method: str, path: str, **kwargs) -> dict:
    resp = requests.request(
        method, f"{BASE_URL}{path}",
        auth=AUTH, headers=HEADERS, timeout=15, **kwargs,
    )
    if not resp.ok:
        raise JiraError(f"Jira returned {resp.status_code}: {resp.text[:300]}")
    return resp.json() if resp.text else {}


def whoami() -> dict:
    return _request("GET", "/rest/api/3/myself")


def list_projects() -> list[dict]:
    return _request("GET", "/rest/api/3/project/search").get("values", [])

PROJECT_KEY = os.getenv("JIRA_PROJECT_KEY", "")


def _adf(text: str) -> dict:
    """Wrap plain text in the JSON format Jira Cloud requires."""
    paragraphs = [
        {"type": "paragraph", "content": [{"type": "text", "text": line}]}
        for line in text.split("\n") if line.strip()
    ] or [{"type": "paragraph", "content": []}]
    return {"type": "doc", "version": 1, "content": paragraphs}


def list_issue_types(project_key: str = PROJECT_KEY) -> list[str]:
    data = _request("GET", f"/rest/api/3/project/{project_key}")
    return [t["name"] for t in data.get("issueTypes", [])]


def create_issue(summary: str, description: str, requester: str,
                 labels: list[str] | None = None,
                 issue_type: str = "Task") -> dict:
    body = f"Requested by: {requester}\n{description}"
    payload = {
        "fields": {
            "project": {"key": PROJECT_KEY},
            "issuetype": {"name": issue_type},
            "summary": summary,
            "description": _adf(body),
            "labels": [f"requester-{requester}"] + (labels or []),
        }
    }
    return _request("POST", "/rest/api/3/issue", json=payload)


def get_issue(key: str) -> dict:
    data = _request("GET", f"/rest/api/3/issue/{key}")
    f = data["fields"]
    return {
        "key": data["key"],
        "summary": f["summary"],
        "status": f["status"]["name"],
        "labels": f.get("labels", []),
    }

def get_transitions(key: str) -> list[dict]:
    data = _request("GET", f"/rest/api/3/issue/{key}/transitions")
    return [
        {"id": t["id"], "name": t["name"], "to": t["to"]["name"]}
        for t in data["transitions"]
    ]


def move_issue(key: str, target_status: str) -> dict:
    options = get_transitions(key)
    match = next(
        (t for t in options if t["to"].lower() == target_status.lower()), None
    )
    if match is None:
        available = [t["to"] for t in options]
        raise JiraError(f"{key} cannot move to '{target_status}'. Available: {available}")
    _request("POST", f"/rest/api/3/issue/{key}/transitions",
             json={"transition": {"id": match["id"]}})
    return get_issue(key)


def add_comment(key: str, text: str) -> dict:
    return _request("POST", f"/rest/api/3/issue/{key}/comment",
                    json={"body": _adf(text)})



def _adf_text(doc) -> str:
    """Flatten Jira's rich-text format back to plain lines."""
    def inline(node):
        if node.get("type") == "text":
            return node.get("text", "")
        return "".join(inline(c) for c in node.get("content", []))
    return "\n".join(inline(b) for b in (doc or {}).get("content", []))


def search_issues(jql: str, limit: int = 100) -> list[dict]:
    data = _request("POST", "/rest/api/3/search/jql", json={
        "jql": jql, "maxResults": limit,
        "fields": ["summary", "status", "labels", "created", "description", "priority"],
    })
    rows = []
    for issue in data.get("issues", []):
        f = issue["fields"]
        rows.append({
            "key": issue["key"],
            "summary": f.get("summary", ""),
            "status": (f.get("status") or {}).get("name", ""),
            "labels": f.get("labels", []),
            "created": (f.get("created") or "")[:10],
            "description": _adf_text(f.get("description")),
            "priority": (f.get("priority") or {}).get("name"),
        })
    return rows