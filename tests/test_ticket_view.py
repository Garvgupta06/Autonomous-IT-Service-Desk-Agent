"""Who sees which Jira ticket, and how a Jira issue becomes a UI row. No network."""
from src.jira import client
from src.tickets.view import search_for, to_ui_ticket

ISSUE = {"key": "DESK-5", "summary": "VPN drops", "status": "In Progress", "created": "2026-12-01",
         "labels": ["requester-a@x.com", "desk-agent", "Network"], "priority": None,
         "description": "Requested by: a@x.com\nCategory: Network\nPriority: High\nVPN disconnects every hour"}


def test_employee_search_is_limited_to_own_label():
    jql = search_for("employee", "a@x.com", "DESK")
    assert 'labels = "requester-a@x.com"' in jql and 'project = "DESK"' in jql


def test_admin_search_has_no_label_filter():
    assert "labels" not in search_for("it_admin", "boss@x.com", "DESK")


def test_quotes_in_an_email_cannot_break_out_of_the_search():
    jql = search_for("employee", 'a"@x.com OR project = "X', "DESK")
    assert jql.count('labels = ') == 1 and '\\"' in jql


def test_issue_becomes_ui_row():
    row = to_ui_ticket(ISSUE)
    assert row == {"id": "DESK-5", "title": "VPN drops", "category": "Network", "priority": "High",
                   "status": "In Progress", "created": "2026-12-01",
                   "description": "VPN disconnects every hour", "requester": "a@x.com"}


def test_missing_priority_and_category_get_defaults():
    row = to_ui_ticket({**ISSUE, "labels": ["desk-agent"], "description": "just text"})
    assert row["priority"] == "Medium" and row["category"] == "General" and row["requester"] == ""


def test_search_issues_reads_jira_json(monkeypatch):
    fake = {"issues": [{"key": "DESK-9", "fields": {
        "summary": "S", "status": {"name": "To Do"}, "labels": ["x"], "created": "2026-12-02T10:00:00.000+0530",
        "priority": {"name": "Low"},
        "description": {"type": "doc", "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "line one"}]},
            {"type": "paragraph", "content": [{"type": "text", "text": "line two"}]}]}}}]}
    monkeypatch.setattr(client, "_request", lambda *a, **k: fake)
    row = client.search_issues('project = "DESK"')[0]
    assert row["key"] == "DESK-9" and row["created"] == "2026-12-02" and row["description"] == "line one\nline two"