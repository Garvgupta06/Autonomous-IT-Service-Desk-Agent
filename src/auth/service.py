"""Registration, login and team rules. No web code here, so it is easy to test.

Rules that matter:
- Anyone can register, and always becomes an employee with no team.
- Nobody can become it_admin through this code. Admins are created only with
  `python -m src.auth.create_admin` on the machine itself.
- A manager adds people to their own team. Only an admin picks any team or changes roles.
- Role changes through the API are limited to employee and manager.
"""
import re

from src.auth import store
from src.auth.security import hash_password, verify_password, make_token
from src.tickets.rbac import POLICY

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD = 8
ASSIGNABLE_ROLES = {"employee", "manager"}      # never it_admin, never desk_agent


class AuthError(Exception):
    """Something the caller did wrong. The message is safe to show."""


class Forbidden(AuthError):
    """The caller is not allowed to do this."""


def _clean(email: str) -> str:
    return (email or "").strip().lower()


def register(email: str, password: str) -> dict:
    email = _clean(email)
    if not EMAIL.match(email):
        raise AuthError("Enter a valid email address.")
    if len(password or "") < MIN_PASSWORD:
        raise AuthError(f"Password must be at least {MIN_PASSWORD} characters.")
    from src.tickets.rbac import USERS
    if email in USERS or not store.insert(email, hash_password(password), "employee"):
        raise AuthError("That email is already registered.")
    return {"id": email, "role": "employee", "team": None}


def login(email: str, password: str) -> dict:
    user = store.find(_clean(email))
    # same message for unknown user and wrong password
    if not user or not verify_password(password or "", user["password_hash"]):
        raise AuthError("Wrong email or password.")
    return {"token": make_token(user["id"]),
            "user": {"id": user["id"], "role": user["role"], "team": user["team"]}}


def _actor(actor_id: str) -> dict:
    user = store.find(actor_id)
    if not user:
        raise Forbidden("Unknown user.")
    return user


def add_to_team(actor_id: str, email: str, team: str | None = None) -> dict:
    actor = _actor(actor_id)
    if actor["role"] == "manager":
        if not actor["team"]:
            raise Forbidden("You have no team yet. Ask an admin to assign one.")
        if team and team != actor["team"]:
            raise Forbidden("Managers can only add people to their own team.")
        team = actor["team"]
    elif actor["role"] == "it_admin":
        if not team:
            raise AuthError("Say which team.")
    else:
        raise Forbidden("Only managers and admins can add people to a team.")

    target = store.find(_clean(email))
    if not target:
        raise AuthError("No registered user with that email.")
    if target["role"] != "employee":
        raise AuthError("Only employees can be added to a team this way.")
    if target["team"] and target["team"] != team:
        raise AuthError(f"That person is already in team '{target['team']}'.")
    store.update(target["id"], team=team)
    return {"id": target["id"], "role": target["role"], "team": team}


def set_role(actor_id: str, email: str, role: str) -> dict:
    actor = _actor(actor_id)
    if actor["role"] != "it_admin":
        raise Forbidden("Only an admin can change roles.")
    if role not in ASSIGNABLE_ROLES or role not in POLICY:
        raise Forbidden("Roles other than employee and manager cannot be assigned here.")
    target = store.find(_clean(email))
    if not target:
        raise AuthError("No registered user with that email.")
    if target["role"] == "it_admin":
        raise Forbidden("Admin accounts cannot be changed here.")
    store.update(target["id"], role=role)
    return {"id": target["id"], "role": role, "team": target["team"]}


def create_admin(email: str, password: str) -> dict:
    """Only called from the command line script, never from a web route."""
    email = _clean(email)
    if not EMAIL.match(email) or len(password) < MIN_PASSWORD:
        raise AuthError("Valid email and a password of 8+ characters are needed.")
    ph = hash_password(password)
    if not store.insert(email, ph, "it_admin"):
        store.update(email, role="it_admin", password_hash=ph)
    return {"id": email, "role": "it_admin"}
