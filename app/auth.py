import hmac
import re
import secrets
from functools import wraps
from typing import Any, Dict, Optional, Tuple

from flask import flash, g, jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from app.db import get_db

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
VALID_ROLES = {"student", "staff"}


def get_csrf_token() -> str:
    """Return or generate a per-session CSRF token."""
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def validate_csrf_token() -> bool:
    """Validate CSRF token submitted via form field or HTTP header."""
    expected = session.get("_csrf_token", "")
    submitted = request.form.get("_csrf_token") or request.headers.get("X-CSRF-Token", "")
    if not expected or not submitted:
        return False
    return hmac.compare_digest(str(expected), str(submitted))


def get_current_user() -> Optional[Dict[str, Any]]:
    """Return the authenticated user dict for the current request, or None."""
    if hasattr(g, "current_user"):
        return g.current_user

    user_id = session.get("user_id")
    if not user_id:
        g.current_user = None
        return None

    row = get_db().execute(
        """
        SELECT id, full_name, email, campus_id, role, department, phone, created_at
        FROM users
        WHERE id = ?
        """,
        (user_id,),
    ).fetchone()
    g.current_user = dict(row) if row else None
    if g.current_user is None:
        session.pop("user_id", None)
    return g.current_user


def is_privileged(user: Optional[Dict[str, Any]]) -> bool:
    """Return True for Campus Security Admin or Staff reviewers."""
    return bool(user and user.get("role") in ("staff", "admin"))


def login_required(view):
    """Redirect unauthenticated web visitors to the login page."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if get_current_user() is None:
            flash("Please sign in to access that campus portal feature.", "warning")
            return redirect(url_for("web.login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def staff_or_admin_required(view):
    """Restrict web view to Staff and Campus Security Admin users."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = get_current_user()
        if user is None:
            flash("Please sign in to access the verification desk.", "warning")
            return redirect(url_for("web.login", next=request.path))
        if not is_privileged(user):
            flash("Only campus staff or security admins can access the Verification Desk.", "danger")
            return redirect(url_for("web.dashboard"))
        return view(*args, **kwargs)

    return wrapped


def api_login_required(view):
    """Return 401 JSON error for unauthenticated API requests."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if get_current_user() is None:
            return jsonify({"error": "Authentication required. Please sign in first."}), 401
        return view(*args, **kwargs)

    return wrapped


def register_user(
    full_name: str,
    email: str,
    campus_id: str,
    password: str,
    role: str = "student",
    department: str = "",
    phone: str = "",
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Validate and create a new Student or Staff user account."""
    full_name = (full_name or "").strip()
    email = (email or "").strip().lower()
    campus_id = (campus_id or "").strip().upper()
    role = (role or "student").strip().lower()
    department = (department or "").strip()
    phone = (phone or "").strip()

    if len(full_name) < 2:
        return None, "Full name must be at least 2 characters."
    if not EMAIL_REGEX.match(email):
        return None, "Please enter a valid campus email address."
    if len(campus_id) < 4:
        return None, "Campus ID / Roll Number must be at least 4 characters."
    if len(password or "") < 6:
        return None, "Password must be at least 6 characters long."
    if role not in VALID_ROLES:
        role = "student"

    db = get_db()
    existing = db.execute(
        "SELECT id FROM users WHERE email = ? OR campus_id = ?",
        (email, campus_id),
    ).fetchone()
    if existing:
        return None, "An account with this email or Campus ID already exists."

    cur = db.execute(
        """
        INSERT INTO users (full_name, email, campus_id, role, department, phone, password_hash)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (full_name, email, campus_id, role, department, phone, generate_password_hash(password)),
    )
    db.commit()
    user_row = db.execute(
        "SELECT id, full_name, email, campus_id, role, department, phone, created_at FROM users WHERE id = ?",
        (cur.lastrowid,),
    ).fetchone()
    return dict(user_row), None


def authenticate_user(identifier: str, password: str) -> Optional[Dict[str, Any]]:
    """Authenticate by campus email or campus ID and password."""
    identifier = (identifier or "").strip()
    if not identifier or not password:
        return None

    db = get_db()
    row = db.execute(
        """
        SELECT * FROM users
        WHERE lower(email) = lower(?) OR upper(campus_id) = upper(?)
        """,
        (identifier, identifier),
    ).fetchone()
    if not row or not check_password_hash(row["password_hash"], password):
        return None

    user_dict = dict(row)
    user_dict.pop("password_hash", None)
    return user_dict
