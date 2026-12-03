from datetime import datetime
from typing import Literal
from pydantic import BaseModel
from src.state import AgentState
from src.orchestrator.classifier import llm
from src.orchestrator.permissions import role_of, is_allowed
from dataclasses import asdict
from src.scanner.checks import run_for
from src.scanner.fixes import run_fix, FIX_CHECK, compare_findings
import re
from src.orchestrator import escalation

class ActionChoice(BaseModel):
    action: Literal["unlock_account", "grant_access", "unknown"]

action_llm = llm.with_structured_output(ActionChoice)

AUDIT_LOG = []

def log(user_id, action, outcome):
    AUDIT_LOG.append({"time": datetime.now().isoformat(), "user": user_id,
                      "action": action, "outcome": outcome})
    print("AUDIT:", AUDIT_LOG[-1])

# mocked executors: stand-ins for real AD / SaaS API calls
EXECUTORS = {
    "unlock_account": lambda uid: f"Account unlocked for {uid}. (simulated)",
    "grant_access":   lambda uid: f"Access granted to {uid}. (simulated)",
}

def propose_action(state: AgentState) -> dict:
    choice = action_llm.invoke([
        ("system", "Pick the IT action the user is requesting: "
                   "unlock_account, grant_access, or unknown."),
        ("human", state["user_message"]),
    ])
    action = choice.action
    uid = state["user_id"]

    if action == "unknown":
        return {"response": "I can unlock accounts or grant access. Which one do you need?",
                "pending_action": None}

    role = role_of(uid)
    if not is_allowed(uid, action):
        log(uid, action, "DENIED")
        return {"response": f"Your role ({role}) isn't permitted to {action}. "
                            "I've escalated this to IT staff.",
                "pending_action": None}

    return {"response": f"I can {action} for you. Reply 'yes' to approve or 'no' to cancel.",
            "pending_action": action}

YES_ANSWERS = {"yes", "y", "approve", "ok", "okay", "sure", "yes please", "do it"}


def handle_approval(state: AgentState) -> dict:
    uid, action = state["user_id"], state["pending_action"]
    answer = re.sub(r"[^a-z ]", "", state["user_message"].lower()).strip()   # "Yes." -> "yes"
    if answer in YES_ANSWERS:
        # check again now: the role must still allow it at the moment it runs
        needed = "fix.run" if action.startswith("fix:") else action
        if not is_allowed(uid, needed):
            log(uid, action, "DENIED AT EXECUTION")
            return {"response": "Your role is not permitted to do that, so nothing was changed.",
                    "pending_action": None}
        if action.startswith("fix:"):
            return run_approved_fix(state)
        result = EXECUTORS[action](uid)
        log(uid, action, "EXECUTED")
        return {"response": result, "pending_action": None}
    log(uid, action, "CANCELLED")
    return {"response": "Cancelled. No changes were made.", "pending_action": None}

def run_approved_fix(state: AgentState) -> dict:
    uid = state["user_id"]
    fix_id = state["pending_action"].split(":", 1)[1]
    try:
        result = run_fix(fix_id, dry_run=False)
    except Exception as e:
        log(uid, f"fix:{fix_id}", f"FAILED: {e}")
        text = f"The fix failed: {e}. No further changes were made."
        if escalation.enabled():
            key = escalation.escalate(uid, fix_id, state.get("findings") or [], [], [], f"The fix failed: {e}")
            text += _ticket_line(uid, fix_id, key)
        return {"response": text, "pending_action": None}
    log(uid, f"fix:{fix_id}", "EXECUTED")

    before = state.get("findings") or []
    after = [asdict(f) for f in run_for(FIX_CHECK.get(fix_id, "general"))]
    lines = [f"Ran {fix_id}: {result}", "", "Before vs after:"]
    rows = compare_findings(before, after)
    for r in rows:
        lines.append(f"- {r['check']}: {r['before']} -> {r['after']} ({r['result']})")
    if escalation.enabled() and escalation.still_broken(after):
        key = escalation.escalate(uid, fix_id, before, after, rows, "The re-scan still shows a problem.")
        lines.append(_ticket_line(uid, fix_id, key).strip())
    return {"response": "\n".join(lines), "pending_action": None, "findings": after}


def _ticket_line(uid, fix_id, key):
    if key:
        log(uid, f"fix:{fix_id}", f"ESCALATED {key}")
        return f"\n\nThis is not fully resolved, so I raised ticket {key} for IT staff with the details."
    return "\n\nI could not raise a ticket automatically. Please use the ticket form."

