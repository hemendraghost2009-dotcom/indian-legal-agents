"""SQLite-backed user authentication and HttpOnly session management."""

import hashlib
import hmac
import re
import secrets
import time
from http.cookies import SimpleCookie
from typing import Any, Dict, Optional

from .db import get_connection, init_db

SESSION_COOKIE_NAME = "ilg_session"
SESSION_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days


def _hash_password(password: str, salt_hex: str) -> str:
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt_hex),
        200_000,
    )
    return dk.hex()


def _normalize_username(username: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.\-@]", "", (username or "").strip().lower())


def _public_user(row: Any) -> Dict[str, Any]:
    return {
        "user_id": row["user_id"],
        "username": row["username"],
        "full_name": row["full_name"],
    }


def _create_session(user_id: str) -> str:
    init_db()
    now = int(time.time())
    token = secrets.token_urlsafe(32)
    with get_connection() as conn:
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        conn.execute(
            "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (token, user_id, now, now + SESSION_TTL_SECONDS),
        )
        conn.commit()
    return token


def register_user(username: str, password: str, full_name: str = "") -> Dict[str, Any]:
    """Register a new authorised user with salted PBKDF2-HMAC-SHA256 password hash."""
    init_db()
    uname = _normalize_username(username)
    if len(uname) < 3:
        raise ValueError("Username must be at least 3 characters (letters, digits, _, ., -, @).")
    if not password or len(password) < 6:
        raise ValueError("Password must be at least 6 characters.")

    user_id = f"usr_{secrets.token_hex(6)}"
    salt_hex = secrets.token_hex(16)
    pwd_hash = _hash_password(password, salt_hex)
    now = int(time.time())
    fname = (full_name or uname).strip()

    with get_connection() as conn:
        existing = conn.execute("SELECT user_id FROM users WHERE username = ?", (uname,)).fetchone()
        if existing:
            raise ValueError("Username already exists.")
        conn.execute(
            "INSERT INTO users (user_id, username, full_name, salt, password_hash, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, uname, fname, salt_hex, pwd_hash, now),
        )
        conn.commit()

    token = _create_session(user_id)
    return {
        "user": {"user_id": user_id, "username": uname, "full_name": fname},
        "session_token": token,
    }


def login_user(username: str, password: str) -> Dict[str, Any]:
    """Authenticate an existing user and issue an opaque server-side session token."""
    init_db()
    uname = _normalize_username(username)
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM users WHERE username = ?", (uname,)).fetchone()
    if not row:
        raise ValueError("Invalid username or password.")

    candidate_hash = _hash_password(password or "", row["salt"])
    if not hmac.compare_digest(candidate_hash, row["password_hash"]):
        raise ValueError("Invalid username or password.")

    token = _create_session(row["user_id"])
    return {
        "user": _public_user(row),
        "session_token": token,
    }


def logout_token(token: str) -> None:
    if not token:
        return
    init_db()
    with get_connection() as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        conn.commit()


def extract_session_token(cookie_header: str, auth_header: str = "") -> str:
    """Read opaque session token from HttpOnly Cookie or Bearer Authorization header."""
    if auth_header and auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    if not cookie_header:
        return ""
    cookie = SimpleCookie()
    try:
        cookie.load(cookie_header)
    except Exception:
        return ""
    morsel = cookie.get(SESSION_COOKIE_NAME)
    return morsel.value if morsel else ""


def get_authenticated_user(cookie_header: str, auth_header: str = "") -> Optional[Dict[str, Any]]:
    """Return authenticated user dict if valid active session exists, else None."""
    token = extract_session_token(cookie_header, auth_header)
    if not token:
        return None
    init_db()
    now = int(time.time())
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT u.user_id, u.username, u.full_name
            FROM sessions s
            JOIN users u ON u.user_id = s.user_id
            WHERE s.token = ? AND s.expires_at > ?
            """,
            (token, now),
        ).fetchone()
    return _public_user(row) if row else None
