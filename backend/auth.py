"""Authentication: password hashing, JWT issuing/verification, role-based permissions."""
import hashlib
import hmac
import json
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import g, jsonify, request

from .db import get_setting

ITERATIONS = 200_000
TOKEN_HOURS = 8
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def hash_password(pw):
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, ITERATIONS)
    return f"pbkdf2${ITERATIONS}${salt.hex()}${dk.hex()}"


def verify_password(pw, stored):
    try:
        _, it, salt, dk = stored.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), int(it))
        return hmac.compare_digest(calc.hex(), dk)
    except Exception:
        return False


def password_problem(pw):
    if not isinstance(pw, str) or len(pw) < 8:
        return "Password must be at least 8 characters."
    if not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        return "Password must contain letters and numbers."
    return None


def secret(conn):
    env = os.environ.get("METRICLENS_SECRET")
    if env:
        return env
    s = get_setting(conn, "jwt_secret")
    if not s:
        s = secrets.token_hex(32)
        conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES ('jwt_secret', ?)", (s,))
        conn.commit()
    return s


def issue_token(conn, user_id):
    exp = datetime.now(timezone.utc) + timedelta(hours=TOKEN_HOURS)
    return jwt.encode({"sub": str(user_id), "exp": exp}, secret(conn), algorithm="HS256")


def auth_enabled():
    """Login is OFF by default (open workspace). Set METRICLENS_AUTH=on to require sign-in again."""
    return os.environ.get("METRICLENS_AUTH", "off").lower() in ("1", "on", "true", "yes")


def _workspace_user(conn):
    row = conn.execute("SELECT u.*, r.name AS role, r.permissions FROM users u JOIN roles r ON r.id=u.role_id "
                       "WHERE r.name='admin' AND u.is_active=1 ORDER BY u.id LIMIT 1").fetchone()
    if not row:
        return None
    u = dict(row)
    u["permissions"] = json.loads(u["permissions"])
    u["name"] = "Workspace"
    return u


def current_user(conn):
    """Resolve the bearer token to a user row (or None). With auth off, everyone is the workspace user."""
    h = request.headers.get("Authorization", "")
    if not auth_enabled():
        return _workspace_user(conn)
    if not h.startswith("Bearer "):
        return None
    try:
        payload = jwt.decode(h[7:], secret(conn), algorithms=["HS256"])
        row = conn.execute("SELECT u.*, r.name AS role, r.permissions FROM users u JOIN roles r ON r.id=u.role_id "
                           "WHERE u.id=? AND u.is_active=1", (int(payload["sub"]),)).fetchone()
    except (jwt.PyJWTError, ValueError, KeyError):
        return None
    if not row:
        return None
    u = dict(row)
    u["permissions"] = json.loads(u["permissions"])
    return u


def public_user(u):
    return {"id": u["id"], "email": u["email"], "name": u["name"], "role": u["role"],
            "permissions": u["permissions"], "created_at": u["created_at"], "last_login": u.get("last_login")}


def require(permission="read", get_db=None):
    """Route decorator: 401 without a valid token, 403 without the permission."""
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            user = current_user(get_db())
            if not user:
                return jsonify(error="Authentication required"), 401
            if permission and permission not in user["permissions"]:
                return jsonify(error=f"Your role ({user['role']}) is not allowed to do this "
                                     f"(requires '{permission}')."), 403
            g.user = user
            return fn(*a, **kw)
        return wrapper
    return deco
