"""Registered users, kept in a small SQLite file (git-ignored)."""
import os
import sqlite3
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "users.db"


def _db() -> sqlite3.Connection:
    path = os.environ.get("AUTH_DB") or str(DEFAULT_DB)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY, password_hash TEXT NOT NULL,
        role TEXT NOT NULL, team TEXT)""")
    return con


def find(user_id: str) -> dict | None:
    with _db() as con:
        row = con.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def insert(user_id: str, password_hash: str, role: str, team: str | None = None) -> bool:
    """False if the id is already taken."""
    try:
        with _db() as con:
            con.execute("INSERT INTO users (id, password_hash, role, team) VALUES (?,?,?,?)",
                        (user_id, password_hash, role, team))
        return True
    except sqlite3.IntegrityError:
        return False


def update(user_id: str, **fields) -> None:
    allowed = {"role", "team", "password_hash"}
    if not fields or set(fields) - allowed:
        raise ValueError("unsupported field")
    sets = ", ".join(f"{k} = ?" for k in fields)
    with _db() as con:
        con.execute(f"UPDATE users SET {sets} WHERE id = ?", (*fields.values(), user_id))
