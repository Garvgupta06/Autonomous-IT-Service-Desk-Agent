import pytest

from src.auth import service, store
from src.auth.security import hash_password, verify_password, make_token, read_token
from src.tickets.rbac import authorize, PermissionDenied, get_user


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_DB", str(tmp_path / "users.db"))


def _signup(email, role="employee", team=None):
    service.register(email, "password123")
    if role != "employee":
        store.update(email, role=role)
    if team:
        store.update(email, team=team)


# ---------- passwords and tokens ----------

def test_password_is_hashed_and_checked():
    h = hash_password("password123")
    assert "password123" not in h
    assert verify_password("password123", h) and not verify_password("wrong", h)


def test_same_password_gives_different_hashes():
    assert hash_password("password123") != hash_password("password123")


def test_token_round_trip_expiry_and_tampering():
    t = make_token("a@x.com", now=1000)
    assert read_token(t, now=1001) == "a@x.com"
    assert read_token(t, now=1000 + 9 * 3600) is None          # expired
    assert read_token(t[:-2] + "xx", now=1001) is None           # tampered
    assert read_token("garbage") is None


# ---------- registration and login ----------

def test_registration_always_gives_employee_without_team():
    assert service.register("A@Example.com", "password123") == \
        {"id": "a@example.com", "role": "employee", "team": None}


def test_register_validates_input_and_rejects_duplicates():
    with pytest.raises(service.AuthError):
        service.register("not-an-email", "password123")
    with pytest.raises(service.AuthError):
        service.register("a@x.com", "short")
    service.register("a@x.com", "password123")
    with pytest.raises(service.AuthError):
        service.register("A@x.com", "password123")


def test_cannot_register_over_a_policy_file_user():
    with pytest.raises(service.AuthError):
        service.register("u2", "password123")          # u2 is the demo admin id


def test_login_success_and_failure_messages_match():
    _signup("a@x.com")
    out = service.login("a@x.com", "password123")
    assert read_token(out["token"]) == "a@x.com" and out["user"]["role"] == "employee"
    with pytest.raises(service.AuthError) as wrong_pw:
        service.login("a@x.com", "nope")
    with pytest.raises(service.AuthError) as no_user:
        service.login("ghost@x.com", "password123")
    assert str(wrong_pw.value) == str(no_user.value)


# ---------- nobody becomes admin through the API ----------

def test_admin_role_cannot_be_assigned_by_anyone():
    _signup("boss@x.com", "it_admin")
    _signup("e@x.com")
    for role in ("it_admin", "desk_agent", "boss", "banana"):
        with pytest.raises(service.Forbidden):
            service.set_role("boss@x.com", "e@x.com", role)


def test_only_admin_can_change_roles():
    _signup("m@x.com", "manager", "alpha")
    _signup("e@x.com")
    with pytest.raises(service.Forbidden):
        service.set_role("m@x.com", "e@x.com", "manager")
    _signup("root@x.com", "it_admin")
    assert service.set_role("root@x.com", "e@x.com", "manager")["role"] == "manager"


def test_admin_account_cannot_be_demoted_through_the_api():
    _signup("root@x.com", "it_admin")
    _signup("root2@x.com", "it_admin")
    with pytest.raises(service.Forbidden):
        service.set_role("root@x.com", "root2@x.com", "employee")


def test_create_admin_is_the_way_to_get_an_admin():
    assert service.create_admin("it@x.com", "password123")["role"] == "it_admin"
    assert store.find("it@x.com")["role"] == "it_admin"


# ---------- teams ----------

def test_manager_adds_an_employee_to_their_own_team():
    _signup("m@x.com", "manager", "alpha")
    _signup("e@x.com")
    assert service.add_to_team("m@x.com", "e@x.com") == \
        {"id": "e@x.com", "role": "employee", "team": "alpha"}


def test_manager_cannot_use_another_team_or_without_a_team():
    _signup("m@x.com", "manager", "alpha")
    _signup("n@x.com", "manager")
    _signup("e@x.com")
    with pytest.raises(service.Forbidden):
        service.add_to_team("m@x.com", "e@x.com", "beta")
    with pytest.raises(service.Forbidden):
        service.add_to_team("n@x.com", "e@x.com")


def test_employee_cannot_add_anyone():
    _signup("e1@x.com")
    _signup("e2@x.com")
    with pytest.raises(service.Forbidden):
        service.add_to_team("e1@x.com", "e2@x.com", "alpha")


def test_cannot_move_someone_out_of_another_team_or_add_a_manager():
    _signup("m@x.com", "manager", "alpha")
    _signup("e@x.com", team="beta")
    _signup("m2@x.com", "manager", "beta")
    with pytest.raises(service.AuthError):
        service.add_to_team("m@x.com", "e@x.com")
    with pytest.raises(service.AuthError):
        service.add_to_team("m@x.com", "m2@x.com")
    with pytest.raises(service.AuthError):
        service.add_to_team("m@x.com", "ghost@x.com")


def test_admin_picks_the_team():
    _signup("root@x.com", "it_admin")
    _signup("e@x.com")
    with pytest.raises(service.AuthError):
        service.add_to_team("root@x.com", "e@x.com")
    assert service.add_to_team("root@x.com", "e@x.com", "gamma")["team"] == "gamma"


# ---------- registered users work with the policy engine ----------

def test_registered_employee_gets_employee_permissions():
    _signup("e@x.com")
    assert get_user("e@x.com").role == "employee"
    assert authorize("e@x.com", "fix.run")
    with pytest.raises(PermissionDenied):
        authorize("e@x.com", "access.grant")
    with pytest.raises(PermissionDenied):
        authorize("nobody@x.com", "fix.run")


def test_manager_sees_tickets_of_their_team_members():
    from src.tickets.rbac import visible
    _signup("m@x.com", "manager", "alpha")
    _signup("e@x.com", team="alpha")
    _signup("o@x.com", team="beta")
    tickets = [{"key": "1", "reporter": "e@x.com"}, {"key": "2", "reporter": "o@x.com"}]
    assert [t["key"] for t in visible("m@x.com", tickets)] == ["1"]
