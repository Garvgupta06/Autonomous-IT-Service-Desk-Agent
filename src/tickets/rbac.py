import json
from dataclasses import dataclass
from pathlib import Path


class PermissionDenied(Exception):
    """The user's role does not allow this."""


class ApprovalRequired(Exception):
    """Allowed, but a human must approve first. Different from denied."""


@dataclass(frozen=True)
class User:
    id: str
    role: str
    team: str | None = None


@dataclass(frozen=True)
class Grant:
    scope: str                      # "own", "team" or "all"
    needs_approval: bool = False


POLICY_FILE = Path(__file__).resolve().parents[2] / "data" / "access_policy.json"


def load_policy(path: Path = POLICY_FILE) -> tuple[dict, dict]:
    """Read users and role grants from the policy file. Bad data stops start-up
    instead of silently granting or denying the wrong thing."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    policy = {
        role: {action: Grant(g["scope"], g.get("needs_approval", False))
               for action, g in grants.items()}
        for role, grants in data["policy"].items()
    }
    users = {}
    for uid, u in data["users"].items():
        if u["role"] not in policy:
            raise ValueError(f"user '{uid}' has unknown role '{u['role']}'")
        users[uid] = User(uid, u["role"], u.get("team"))
    for role, grants in policy.items():
        for action, g in grants.items():
            if g.scope not in ("own", "team", "all"):
                raise ValueError(f"{role}/{action}: unknown scope '{g.scope}'")
    return users, policy


USERS, POLICY = load_policy()


def get_user(user_id: str) -> User | None:
    """Policy-file users first, then people who registered."""
    if user_id in USERS:
        return USERS[user_id]
    try:
        from src.auth import store
        row = store.find(user_id)
    except Exception:                    # no database yet: treat as unknown
        return None
    return User(row["id"], row["role"], row["team"]) if row and row["role"] in POLICY else None


def _in_scope(user: User, grant: Grant, ticket: dict) -> bool:
    if grant.scope == "all":
        return True
    if grant.scope == "own":
        return ticket["reporter"] == user.id
    if grant.scope == "team":
        reporter = get_user(ticket["reporter"])
        return (reporter is not None
                and user.team is not None
                and reporter.team == user.team)
    return False


def authorize(user_id: str, action: str, ticket: dict | None = None,
              approved: bool = False) -> User:
    user = get_user(user_id)
    if user is None:
        raise PermissionDenied(f"unknown user '{user_id}'")

    grant = POLICY.get(user.role, {}).get(action)
    if grant is None:
        raise PermissionDenied(f"role '{user.role}' cannot {action}")

    if ticket is not None and not _in_scope(user, grant, ticket):
        raise PermissionDenied(f"{user.id} cannot {action} on that ticket")

    if grant.needs_approval and not approved:
        raise ApprovalRequired(f"{action} by {user.role} needs approval")

    return user


def visible(user_id: str, tickets: list[dict]) -> list[dict]:
    """Return only the tickets this user is allowed to see."""
    user = get_user(user_id)
    grant = POLICY.get(user.role, {}).get("ticket.view") if user else None
    if grant is None:
        raise PermissionDenied(f"'{user_id}' cannot view tickets")
    return [t for t in tickets if _in_scope(user, grant, t)]