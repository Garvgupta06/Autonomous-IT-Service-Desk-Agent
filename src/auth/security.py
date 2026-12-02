"""Password hashing and login tokens, standard library only."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time

TOKEN_HOURS = 8
_SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}

# Set AUTH_SECRET in .env so tokens survive a restart. Without it a random
# secret is made at start-up and every login token stops working on restart.
SECRET = (os.environ.get("AUTH_SECRET") or secrets.token_hex(32)).encode()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex),
                                dklen=32, **_SCRYPT)
        return hmac.compare_digest(digest, bytes.fromhex(digest_hex))
    except ValueError:
        return False


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def make_token(user_id: str, now: float | None = None) -> str:
    payload = _b64(json.dumps({"sub": user_id,
                               "exp": int((now or time.time()) + TOKEN_HOURS * 3600)}).encode())
    sig = _b64(hmac.new(SECRET, payload.encode(), hashlib.sha256).digest())
    return f"{payload}.{sig}"


def read_token(token: str, now: float | None = None) -> str | None:
    """Return the user id inside a valid, unexpired token, else None."""
    try:
        payload, sig = token.split(".")
        good = _b64(hmac.new(SECRET, payload.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, good):
            return None
        data = json.loads(_unb64(payload))
        if data["exp"] < (now or time.time()):
            return None
        return data["sub"]
    except (ValueError, KeyError, TypeError):
        return None
