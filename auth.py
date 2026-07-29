"""
Sarvajnaya CRM - Authentication Layer
--------------------------------------
Session-based authentication with salted+hashed passwords (PBKDF2-HMAC-SHA256,
Python standard library only - no extra dependency required), a persistent
"Remember me" session stored in SQLite, and role-based access (Admin /
Employee).

This module only adds two new, additive tables (`users`, `user_sessions`) via
db.py's existing safe-migration pattern. It never touches the leads /
prospects / clients / reminders tables or any existing data.
"""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

import streamlit as st

import db

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

SESSION_DAYS_REMEMBER = 7    # "Remember me" checked   -> session valid 7 days
SESSION_HOURS_DEFAULT = 12   # "Remember me" unchecked -> session valid 12 hrs

# Default accounts created automatically the very first time the app runs
# (only if the users table is empty). Change these passwords after first
# login from the Settings -> Users page, or by editing the database.
DEFAULT_USERS = [
    # username,  password,       full name,        role
    ("admin",    "Admin@123",    "Administrator",  "Admin"),
    ("employee", "Employee@123", "Employee User",  "Employee"),
]


# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------

def hash_password(password: str, salt: str = None) -> str:
    """Return 'salt$hash' using PBKDF2-HMAC-SHA256 with 200,000 iterations."""
    if salt is None:
        salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 200_000)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Constant-time comparison against a stored 'salt$hash' string."""
    try:
        salt, _ = stored_hash.split("$", 1)
    except (ValueError, AttributeError):
        return False
    candidate = hash_password(password, salt)
    return hmac.compare_digest(candidate, stored_hash)


# ---------------------------------------------------------------------------
# Bootstrap default users (runs once - only if the users table is empty)
# ---------------------------------------------------------------------------

def ensure_default_users():
    if db.count_users() == 0:
        for username, password, full_name, role in DEFAULT_USERS:
            db.create_user(username, hash_password(password), full_name, role)


# ---------------------------------------------------------------------------
# Login / logout / session restore
# ---------------------------------------------------------------------------

def _new_token() -> str:
    return secrets.token_urlsafe(32)


def attempt_login(username: str, password: str, remember_me: bool):
    """Validate credentials and, on success, start a session.
    Returns (success: bool, message: str)."""
    username = (username or "").strip()
    if not username or not password:
        return False, "Please enter both username/email and password."

    user = db.get_user_by_username(username)
    if not user or not verify_password(password, user["password_hash"]):
        return False, "Invalid username or password."
    if not user["is_active"]:
        return False, "This account has been disabled. Please contact your administrator."

    token = _new_token()
    hours = SESSION_DAYS_REMEMBER * 24 if remember_me else SESSION_HOURS_DEFAULT
    expires_at = (datetime.utcnow() + timedelta(hours=hours)).isoformat()
    db.create_session(token, user["id"], expires_at)
    db.update_last_login(user["id"])

    _set_logged_in_state(user)
    st.query_params["token"] = token
    return True, "success"


def _set_logged_in_state(user_row: dict):
    st.session_state["auth_user"] = {
        "id": user_row["id"],
        "username": user_row["username"],
        "full_name": user_row["full_name"] or user_row["username"],
        "role": user_row["role"],
    }


def restore_session_from_token():
    """On each app load, if the session isn't already active in this
    Streamlit session_state, try to restore it from the token kept in the
    URL query params. This is what makes 'Remember me' (and a plain page
    refresh) keep the user logged in."""
    if is_logged_in():
        return
    token = st.query_params.get("token")
    if not token:
        return
    session_row = db.get_valid_session(token)
    if not session_row:
        return
    user = db.get_user_by_id(session_row["user_id"])
    if not user or not user["is_active"]:
        return
    _set_logged_in_state(user)


def logout():
    token = st.query_params.get("token")
    if token:
        db.delete_session(token)
    st.session_state.pop("auth_user", None)
    st.query_params.clear()


def current_user():
    return st.session_state.get("auth_user")


def is_logged_in() -> bool:
    return "auth_user" in st.session_state


def is_admin() -> bool:
    user = current_user()
    return bool(user and user["role"] == "Admin")


# ---------------------------------------------------------------------------
# Permission helpers
# ---------------------------------------------------------------------------
# These are the single source of truth for what a role is allowed to do.
# UI code uses can_edit()/is_admin() to decide what to *show*. Every
# function in db.py that changes data must ALSO be preceded by a call to
# require_admin() at the point of use, so that an Employee session can never
# trigger a write even if a control were somehow rendered or triggered for
# them. This is intentional defense-in-depth: hiding a button is not access
# control, so both layers are required.

def can_edit() -> bool:
    """True if the current user may create, edit, delete or convert any CRM
    record (Leads/Prospects/Clients/Reminders/follow-ups). Currently this is
    Admin-only; Employee/User accounts are strictly read-only."""
    return is_admin()


def require_admin():
    """Hard server-side gate for Admin-only actions (record writes, user
    management, etc). Call this immediately before performing the actual
    change - not just before showing the button for it. If the current
    session is not an Admin, the action is refused, an error is shown, and
    script execution stops so nothing further in this run can execute."""
    if not is_admin():
        st.error("🚫 Permission denied: this action requires Administrator access.")
        st.stop()


def require_login():
    """Hard server-side gate confirming a session exists at all. Mainly
    useful as a safety net for code paths reachable outside the normal
    st.stop()-guarded login flow in sarvajnaya_dashboard.py."""
    if not is_logged_in():
        st.error("🚫 You must be logged in to do that.")
        st.stop()
