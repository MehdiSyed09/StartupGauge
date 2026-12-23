"""The session cookie and who is signed in. Every other module asks here."""
from __future__ import annotations

import datetime as dt
import hashlib
import secrets
import uuid

from fastapi import Cookie, Depends, HTTPException, Request, Response
from sqlalchemy import func, insert, select, update

from .. import security as sec
from ..config import settings
from ..store import db

COOKIE = "sg_session"
DEFAULT_SETTINGS = {"language": "auto", "answer_length": "normal", "email_updates": False}


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def public(u: dict) -> dict:
    return {"id": u["id"], "email": u["email"], "name": u["name"], "picture": u.get("picture"),
            "provider": u["provider"], "role": u["role"], "occupation": u.get("occupation"),
            "organisation": u.get("organisation"), "city": u.get("city"),
            "settings": {**DEFAULT_SETTINGS, **(u.get("settings") or {})}, "created_at": u["created_at"],
            "two_step": bool(u.get("totp_enabled")), "email_verified": u.get("email_verified") is not False,
            "language": u.get("language") or "en"}


def is_admin_email(email: str) -> bool:
    return email.lower() in {e.strip().lower() for e in settings.admin_emails.split(",") if e.strip()}


def new_user(c, **values) -> str:
    # the first real account becomes the admin; a demo account never does
    first = values.get("provider") != "demo" and c.execute(
        select(func.count()).select_from(db.users).where(db.users.c.provider != "demo")).scalar() == 0
    uid = str(uuid.uuid4())
    role = "admin" if first or is_admin_email(values["email"]) else "founder"
    now = db.now()
    values.setdefault("email_verified", values.get("provider") != "email")
    values.setdefault("language", "en")
    c.execute(insert(db.users).values(id=uid, role=role, created_at=now, last_login=now, is_active=True,
                                      settings=dict(DEFAULT_SETTINGS), failed_logins=0, **values))
    return uid


def load_user(c, uid: str) -> dict:
    return dict(c.execute(select(db.users).where(db.users.c.id == uid)).first()._mapping)


def start_session(resp: Response, request: Request, user_id: str, remember: bool = True) -> str:
    token = secrets.token_urlsafe(32)
    exp = dt.datetime.now() + (dt.timedelta(days=settings.session_days) if remember
                               else dt.timedelta(hours=settings.remember_me_off_hours))
    with db.engine().begin() as c:
        c.execute(insert(db.sessions).values(token_hash=hash_token(token), user_id=user_id, created_at=db.now(),
                                             expires_at=exp.isoformat(timespec="seconds"),
                                             public_id=secrets.token_hex(6), last_seen=db.now(),
                                             device=sec.device_name(request.headers.get("user-agent", ""))))
        c.execute(update(db.users).where(db.users.c.id == user_id).values(last_login=db.now()))
    # "Remember me" off: a browser-session cookie (gone when the browser closes) and a short server session
    resp.set_cookie(COOKIE, token, httponly=True, samesite="lax", secure=request.url.scheme == "https",
                    max_age=settings.session_days * 86400 if remember else None, path="/")
    log_usage(user_id, "login")
    return hash_token(token)


def log_usage(user_id: str, event: str) -> None:
    """Module 1 usage event, counted against the user's first workspace (no name or email stored)."""
    with db.engine().connect() as c:
        m = c.execute(select(db.memberships.c.workspace_id).where(db.memberships.c.user_id == user_id)
                      .order_by(db.memberships.c.joined_at)).first()
    db.usage(event, m.workspace_id if m else None)


def current_user(sg_session: str | None = Cookie(default=None)) -> dict | None:
    if not sg_session:
        return None
    with db.engine().connect() as c:
        s = c.execute(select(db.sessions).where(db.sessions.c.token_hash == hash_token(sg_session))).first()
        if not s or s.expires_at < db.now():
            return None
        u = c.execute(select(db.users).where(db.users.c.id == s.user_id)).first()
    if u and u.is_active is False:                 # deactivated by the super admin
        return None
    if not s.last_seen or s.last_seen < (dt.datetime.now() - dt.timedelta(minutes=5)).isoformat(timespec="seconds"):
        with db.engine().begin() as c:              # "last active" on the account page, updated at most every 5 min
            c.execute(update(db.sessions).where(db.sessions.c.token_hash == s.token_hash).values(last_seen=db.now()))
    if not u:
        return None
    # the session row also remembers the chosen workspace (Module 1); kept out of every response
    return {**dict(u._mapping), "_session": s.token_hash, "_workspace": s.workspace_id}


def require_user(user: dict | None = Depends(current_user)) -> dict | None:
    """Founder pages. Returns None (anonymous) when login is not required."""
    if user is None and settings.require_login:
        raise HTTPException(401, "Please sign in.")
    return user


def require_admin(user: dict | None = Depends(current_user)) -> dict | None:
    """Knowledge base changes, API keys, evaluation runs, security log."""
    if user is None:
        raise HTTPException(401, "Please sign in.")
    if user["role"] != "admin":
        raise HTTPException(403, "Only an admin can do this.")
    return user


def need(user):
    if not user:
        raise HTTPException(401, "Please sign in.")
    return user
