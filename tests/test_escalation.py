"""Auto-escalation to Jira after an approved fix. Jira is replaced with a fake: no network, no keys."""
from src.orchestrator import action_agent, escalation

BROKEN = [{"check": "disk", "severity": "bad", "summary": "C: 97% full", "evidence": {"mount": "C:"}}]
FIXED = [{"check": "disk", "severity": "ok", "summary": "C: 60% full", "evidence": {"mount": "C:"}}]
STILL_BROKEN = [{"check": "disk", "severity": "warn", "summary": "C: 90% full", "evidence": {"mount": "C:"}}]
APPROVE = {"user_id": "u1", "user_message": "yes", "pending_action": "fix:clean_temp", "findings": BROKEN}


def _setup(monkeypatch, after, tickets):
    monkeypatch.setattr(action_agent, "run_fix", lambda *a, **k: {"freed_mb": 1.0})
    monkeypatch.setattr(action_agent, "run_for", lambda cat: [type("F", (), {})()])
    monkeypatch.setattr(action_agent, "asdict", lambda f: after[0])
    monkeypatch.setattr(escalation, "create_issue",
                        lambda summary, desc, requester, labels=None: tickets.append((summary, desc, requester, labels)) or {"key": "DESK-42"})


def test_off_by_default_no_ticket(monkeypatch):
    monkeypatch.delenv("AUTO_ESCALATE", raising=False)
    tickets = []
    _setup(monkeypatch, STILL_BROKEN, tickets)
    out = action_agent.handle_approval(dict(APPROVE))
    assert not tickets and "ticket" not in out["response"].lower()


def test_unresolved_creates_ticket_with_before_after(monkeypatch):
    monkeypatch.setenv("AUTO_ESCALATE", "1")
    tickets = []
    _setup(monkeypatch, STILL_BROKEN, tickets)
    out = action_agent.handle_approval(dict(APPROVE))
    assert len(tickets) == 1
    assert "DESK-42" in out["response"]
    assert "C: 97% full -> C: 90% full" in tickets[0][1]
    assert "auto-escalated" in tickets[0][3]
    assert action_agent.AUDIT_LOG[-1]["outcome"] == "ESCALATED DESK-42"


def test_resolved_creates_no_ticket(monkeypatch):
    monkeypatch.setenv("AUTO_ESCALATE", "1")
    tickets = []
    _setup(monkeypatch, FIXED, tickets)
    out = action_agent.handle_approval(dict(APPROVE))
    assert not tickets and "ticket" not in out["response"].lower()


def test_jira_down_does_not_break_the_answer(monkeypatch):
    monkeypatch.setenv("AUTO_ESCALATE", "1")
    _setup(monkeypatch, STILL_BROKEN, [])
    def boom(*a, **k): raise RuntimeError("jira down")
    monkeypatch.setattr(escalation, "create_issue", boom)
    out = action_agent.handle_approval(dict(APPROVE))
    assert out["response"].startswith("Ran clean_temp")
    assert "could not raise a ticket" in out["response"]


def test_failed_fix_creates_ticket(monkeypatch):
    monkeypatch.setenv("AUTO_ESCALATE", "1")
    tickets = []
    _setup(monkeypatch, STILL_BROKEN, tickets)
    def fail(*a, **k): raise RuntimeError("needs administrator rights")
    monkeypatch.setattr(action_agent, "run_fix", fail)
    out = action_agent.handle_approval(dict(APPROVE))
    assert len(tickets) == 1 and "DESK-42" in out["response"]
    assert "needs administrator rights" in tickets[0][1]
