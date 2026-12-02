"""Role checks for the agent. The data lives in data/access_policy.json and is
read by src/tickets/rbac.py; nothing about users or roles is hard-coded here."""

from src.tickets.rbac import USERS, POLICY, PermissionDenied, authorize, get_user

# agent action name -> policy action name
POLICY_ACTION = {"unlock_account": "account.unlock", "grant_access": "access.grant"}

USER_ROLES = {uid: u.role for uid, u in USERS.items()}
ROLE_PERMISSIONS = {
    role: {a for a, p in POLICY_ACTION.items() if p in grants}
    for role, grants in POLICY.items()
}


def is_allowed(user_id: str, action: str) -> bool:
    """action is an agent action ("unlock_account") or a policy action ("fix.run")."""
    try:
        authorize(user_id, POLICY_ACTION.get(action, action))
        return True
    except PermissionDenied:
        return False


def role_of(user_id: str) -> str:
    user = get_user(user_id)
    return user.role if user else "guest"
