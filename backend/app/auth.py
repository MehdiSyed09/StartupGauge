"""Accounts: sign up, sign in, Google, demo accounts, sessions and account options.

Three ways in
  1. Email + password   sign up with name, email, occupation and a password (scrypt-hashed).
  2. Google             "Sign in with Google" (Google Identity Services). The ID token Google gives
                        the browser is verified here: signature, audience (our client ID), issuer,
                        expiry and a verified email. Needs GOOGLE_CLIENT_ID (see docs/GOOGLE_SIGN_IN.md).
  3. Demo account       for trying StartupGauge without an email. It still asks for a name,
                        occupation and organisation, so the profile and answers make sense.

Sessions: an HttpOnly cookie with a random token; only its SHA-256 hash is stored, so a copied
database cannot be used to sign in. Five wrong passwords lock the account for 15 minutes, and
sign-in attempts are rate-limited per computer.

Account options: edit details, change password, answer preferences (language, answer length),
sign out of all devices, download my data, clear my question history, delete my account.

Module 1 additions (docs/decisions.md): email accounts confirm their email before the first sign-in
(link valid 3 days, "Resend email"), "Forgot password?" sends a reset link valid 1 hour and usable once,
"Remember me", page language (English or Urdu), deactivated accounts, sign-up through an invite link,
and usage events for sign-ups and sign-ins.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import secrets
import uuid

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, insert, select, update

from . import security as sec
from .config import settings
from .store import db

COOKIE = "sg_session"
router = APIRouter(prefix="/api", tags=["accounts"])

DEFAULT_SETTINGS = {"language": "auto", "answer_length": "normal", "email_updates": False}


# ------------------------------------------------------------------ helpers
def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def public(u: dict) -> dict:
    return {"id": u["id"], "email": u["email"], "name": u["name"], "picture": u.get("picture"),
            "provider": u["provider"], "role": u["role"], "occupation": u.get("occupation"),
            "organisation": u.get("organisation"), "city": u.get("city"),
            "settings": {**DEFAULT_SETTINGS, **(u.get("settings") or {})}, "created_at": u["created_at"],
            "two_step": bool(u.get("totp_enabled")), "email_verified": u.get("email_verified") is not False,
            "language": u.get("language") or "en"}


def _is_admin_email(email: str) -> bool:
    return email.lower() in {e.strip().lower() for e in settings.admin_emails.split(",") if e.strip()}


def _new_user(c, **values) -> str:
    # the first real account becomes the admin; a demo account never does
    first = values.get("provider") != "demo" and c.execute(
        select(func.count()).select_from(db.users).where(db.users.c.provider != "demo")).scalar() == 0
    uid = str(uuid.uuid4())
    role = "admin" if first or _is_admin_email(values["email"]) else "founder"
    now = db.now()
    values.setdefault("email_verified", values.get("provider") != "email")
    values.setdefault("language", "en")
    c.execute(insert(db.users).values(id=uid, role=role, created_at=now, last_login=now, is_active=True,
                                      settings=dict(DEFAULT_SETTINGS), failed_logins=0, **values))
    return uid


def _get(c, uid: str) -> dict:
    return dict(c.execute(select(db.users).where(db.users.c.id == uid)).first()._mapping)


def _start_session(resp: Response, request: Request, user_id: str, remember: bool = True) -> str:
    token = secrets.token_urlsafe(32)
    exp = dt.datetime.now() + (dt.timedelta(days=settings.session_days) if remember
                               else dt.timedelta(hours=settings.remember_me_off_hours))
    with db.engine().begin() as c:
        c.execute(insert(db.sessions).values(token_hash=_hash(token), user_id=user_id, created_at=db.now(),
                                             expires_at=exp.isoformat(timespec="seconds"),
                                             public_id=secrets.token_hex(6), last_seen=db.now(),
                                             device=sec.device_name(request.headers.get("user-agent", ""))))
        c.execute(update(db.users).where(db.users.c.id == user_id).values(last_login=db.now()))
    # "Remember me" off: a browser-session cookie (gone when the browser closes) and a short server session
    resp.set_cookie(COOKIE, token, httponly=True, samesite="lax", secure=request.url.scheme == "https",
                    max_age=settings.session_days * 86400 if remember else None, path="/")
    _usage_for(user_id, "login")
    return _hash(token)


def _usage_for(user_id: str, event: str) -> None:
    """Module 1 usage event, counted against the user's first workspace (no name or email stored)."""
    with db.engine().connect() as c:
        m = c.execute(select(db.memberships.c.workspace_id).where(db.memberships.c.user_id == user_id)
                      .order_by(db.memberships.c.joined_at)).first()
    db.usage(event, m.workspace_id if m else None)


def current_user(sg_session: str | None = Cookie(default=None)) -> dict | None:
    if not sg_session:
        return None
    with db.engine().connect() as c:
        s = c.execute(select(db.sessions).where(db.sessions.c.token_hash == _hash(sg_session))).first()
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


# ------------------------------------------------------------------ request bodies
class SignUpIn(BaseModel):
    name: str = Field(max_length=80)
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)
    occupation: str = Field(default="", max_length=80)
    organisation: str = Field(default="", max_length=120)
    accept_terms: bool = False
    invite_token: str = Field(default="", max_length=100)    # signing up from an invite link
    language: str = Field(default="en", max_length=4)


class SignInIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)
    code: str = Field(default="", max_length=12)      # two-step verification code or backup code
    remember: bool = True                              # "Remember me"


class DemoIn(BaseModel):
    name: str = Field(max_length=80)
    occupation: str = Field(max_length=80)
    organisation: str = Field(default="", max_length=120)
    city: str = Field(default="", max_length=60)
    reason: str = Field(default="", max_length=200)


class GoogleIn(BaseModel):
    credential: str = Field(max_length=5000)


class DetailsIn(BaseModel):
    name: str = Field(max_length=80)
    occupation: str = Field(default="", max_length=80)
    organisation: str = Field(default="", max_length=120)
    city: str = Field(default="", max_length=60)


class PasswordIn(BaseModel):
    current_password: str = Field(default="", max_length=128)
    new_password: str = Field(max_length=128)


class SettingsIn(BaseModel):
    language: str = "auto"
    answer_length: str = "normal"
    email_updates: bool = False


class DeleteIn(BaseModel):
    confirm: str = Field(max_length=20)
    password: str = Field(default="", max_length=128)


# ------------------------------------------------------------------ sign up / sign in
@router.get("/auth/config")
async def auth_config():
    return {"google_client_id": settings.google_client_id or None, "require_login": settings.require_login,
            "demo_login": settings.allow_demo_login, "email_login": True}


@router.post("/auth/signup")
async def signup(body: SignUpIn, request: Request, response: Response):
    sec.limit_auth(request)
    name = sec.clean_text(body.name, "your name", 80, required=True)
    email = sec.check_email(body.email)
    sec.check_password(body.password, email, name)
    if not body.accept_terms:
        raise HTTPException(400, "Please agree to the terms and privacy notice before creating an account.")
    lang = body.language if body.language in ("en", "ur") else "en"
    # signing up from an invite sent to this same address proves the email, so no second email is needed
    invited = False
    if body.invite_token:
        from .module1.workspaces import _invite_status, find_invite
        inv, _ws = find_invite(body.invite_token)
        invited = bool(inv and _invite_status(inv) == "open" and inv.email.lower() == email)
    must_verify = settings.email_verification == "mandatory" and not invited
    with db.engine().begin() as c:
        if c.execute(select(db.users.c.id).where(db.users.c.email == email)).first():
            raise HTTPException(409, "An account with this email already exists. Please sign in instead.")
        # Module 1, step 11: super admins sign in with a long password (the first real account becomes the super admin)
        first = not c.execute(select(func.count()).select_from(db.users).where(db.users.c.provider != "demo")).scalar()
        if (first or _is_admin_email(email)) and len(body.password) < SUPER_ADMIN_MIN:
            raise HTTPException(400, f"This first account becomes the super admin, so it needs a long password: "
                                     f"at least {SUPER_ADMIN_MIN} characters.")
        uid = _new_user(c, email=email, name=name, provider="email", provider_sub=email,
                        password_hash=sec.hash_password(body.password), email_verified=not must_verify, language=lang,
                        occupation=sec.clean_text(body.occupation, "occupation", 80),
                        organisation=sec.clean_text(body.organisation, "organisation", 120))
        user = _get(c, uid)
    db.audit("signup", "email", uid)
    db.usage("signup", None)
    if must_verify:
        _send_verification(user)
        return {**public(user), "verify_needed": True}
    sess = _start_session(response, request, uid)
    if invited:
        from .module1.workspaces import accept_invite
        accept_invite(body.invite_token, {**user, "_session": sess})
    return public(user)


def _send_verification(u: dict) -> None:
    from .module1 import emailer, tokens
    token = tokens.make("verify", u["id"], settings.verify_link_days * 1440, u["email"])
    emailer.send("verify", u["email"], u.get("language") or "en", name=u["name"],
                 link=emailer.link("verify", token), days=settings.verify_link_days)


CODE_NEEDED = "Enter the 6-digit code from your authenticator app."
SUPER_ADMIN_MIN = 14
VERIFY_FIRST = "Please confirm your email first. Open the link we sent you, or use \"Resend email\"."
DEACTIVATED = "This account has been deactivated. Contact the StartupGauge team."


def _second_step_ok(c, u: dict, code: str, events: list | None = None) -> bool:
    """A current authenticator code, or an unused backup code (which is then used up)."""
    if sec.verify_totp(sec.decrypt(u.get("totp_secret") or ""), code):
        return True
    h = hashlib.sha256(code.strip().replace(" ", "").encode()).hexdigest()
    codes = list(u.get("backup_codes") or [])
    if h in codes:
        codes.remove(h)
        c.execute(update(db.users).where(db.users.c.id == u["id"]).values(backup_codes=codes))
        if events is not None:
            events.append(("backup_code_used", f"{len(codes)} left", u["id"]))
        return True
    return False


@router.post("/auth/signin")
async def signin(body: SignInIn, request: Request, response: Response):
    sec.limit_auth(request)
    email = sec.check_email(body.email)
    error: HTTPException | None = None
    events: list[tuple[str, str, str | None]] = []
    # decide inside one transaction, raise only after it is committed, so failed-attempt counters and
    # lockouts are really saved (raising inside the block would roll them back)
    with db.engine().begin() as c:
        row = c.execute(select(db.users).where(db.users.c.email == email)).first()
        u = dict(row._mapping) if row else None

        def fail(reason: str, message: str) -> HTTPException:
            fails = (u.get("failed_logins") or 0) + 1
            lock = None
            if fails >= settings.max_failed_logins:
                lock = (dt.datetime.now() + dt.timedelta(minutes=15)).isoformat(timespec="seconds")
                fails = 0
                events.append(("account_locked", "15 minutes", u["id"]))
            c.execute(update(db.users).where(db.users.c.id == u["id"]).values(failed_logins=fails, locked_until=lock))
            events.append(("signin_failed", reason, u["id"]))
            return HTTPException(401, message)

        if u and u.get("locked_until") and u["locked_until"] > db.now():
            error = HTTPException(423, "Too many wrong attempts. This account is locked for 15 minutes.")
        elif not u or u["provider"] != "email":
            events.append(("signin_failed", email.split("@")[-1], None))
            error = (HTTPException(400, "This account uses Google. Please use \"Sign in with Google\".")
                     if u and u["provider"] == "google" else HTTPException(401, "That email and password do not match."))
        elif not sec.verify_password(body.password, u.get("password_hash")):
            error = fail("wrong password", "That email and password do not match.")
        elif u.get("is_active") is False:
            error = HTTPException(403, DEACTIVATED)
        elif u.get("email_verified") is False and settings.email_verification == "mandatory":
            error = HTTPException(403, VERIFY_FIRST)
        elif u.get("totp_enabled") and not body.code.strip():
            error = HTTPException(401, CODE_NEEDED)
        elif u.get("totp_enabled") and not _second_step_ok(c, u, body.code, events):
            error = fail("wrong two-step code", "That code is not right. Use the current 6-digit code or one of your backup codes.")
        else:
            c.execute(update(db.users).where(db.users.c.id == u["id"]).values(failed_logins=0, locked_until=None))
    for action, detail, uid in events:
        db.audit(action, detail, uid)
    if error:
        raise error
    _start_session(response, request, u["id"], body.remember)
    db.audit("signin", "email", u["id"])
    return public(u)


@router.post("/auth/google")
async def signin_google(body: GoogleIn, request: Request, response: Response):
    sec.limit_auth(request)
    if not settings.google_client_id:
        raise HTTPException(400, "Google sign-in is not set up yet. Add GOOGLE_CLIENT_ID (see docs/GOOGLE_SIGN_IN.md).")
    try:
        from google.auth.transport import requests as g_requests
        from google.oauth2 import id_token
        info = id_token.verify_oauth2_token(body.credential, g_requests.Request(), settings.google_client_id,
                                            clock_skew_in_seconds=10)
    except ValueError as e:                       # bad signature, wrong audience, expired ...
        raise HTTPException(401, f"Google sign-in failed: {e}")
    except Exception as e:  # noqa: BLE001        # could not reach Google to fetch its keys
        raise HTTPException(503, f"Could not reach Google to check the sign-in ({type(e).__name__}). Check the internet.")
    if info.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        raise HTTPException(401, "Wrong token issuer.")
    if not info.get("email_verified"):
        raise HTTPException(401, "Your Google email is not verified.")
    email = info["email"].lower()
    with db.engine().begin() as c:
        row = c.execute(select(db.users).where(db.users.c.email == email)).first()
        if row:
            if row.is_active is False:
                raise HTTPException(403, DEACTIVATED)
            # Google has checked this address, so an unconfirmed email account with it counts as confirmed
            c.execute(update(db.users).where(db.users.c.id == row.id)
                      .values(picture=info.get("picture"), provider_sub=info["sub"], email_verified=True))
            uid = row.id
        else:
            uid = _new_user(c, email=email, name=info.get("name") or email, picture=info.get("picture"),
                            provider="google", provider_sub=info["sub"])
            db.usage("signup", None)
        user = _get(c, uid)
    _start_session(response, request, uid)
    db.audit("signin", "google", uid)
    return public(user)


@router.post("/auth/demo")
async def signin_demo(body: DemoIn, request: Request, response: Response):
    """A demo account is a real account with a generated address. It asks who you are, so the
    assistant can still talk to you properly; delete it any time from Account."""
    sec.limit_auth(request)
    if not settings.allow_demo_login:
        raise HTTPException(403, "Demo accounts are switched off.")
    name = sec.clean_text(body.name, "your name", 80, required=True)
    occupation = sec.clean_text(body.occupation, "your occupation", 80, required=True)
    with db.engine().begin() as c:
        uid = _new_user(c, email=f"demo-{secrets.token_hex(4)}@demo.startupgauge.local", name=name, provider="demo",
                        provider_sub="demo", occupation=occupation,
                        organisation=sec.clean_text(body.organisation, "organisation", 120),
                        city=sec.clean_text(body.city, "city", 60))
        user = _get(c, uid)
    _start_session(response, request, uid)
    db.audit("signup", "demo", uid)
    db.usage("signup", None)
    return public(user)


@router.get("/auth/me")
async def me(user: dict | None = Depends(current_user)):
    if not user:
        raise HTTPException(401, "Not signed in.")
    from .module1.workspaces import current_workspace, my_workspaces, ws_public
    ws = current_workspace(user)
    with db.engine().connect() as c:
        prof = c.execute(select(db.profiles.c.completed).where(
            db.profiles.c.user_id == (ws["id"] if ws else user["id"]))).first()
    return {**public(user), "onboarded": bool(prof and prof.completed),
            "workspace": ws_public(ws) if ws else None,
            "workspaces": [ws_public({**w, "my_role": w["role"]}) for w in my_workspaces(user["id"])]}


@router.post("/auth/logout")
async def logout(response: Response, sg_session: str | None = Cookie(default=None)):
    if sg_session:
        with db.engine().begin() as c:
            c.execute(delete(db.sessions).where(db.sessions.c.token_hash == _hash(sg_session)))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


# ------------------------------------------------------------------ account options
def _need(user):
    if not user:
        raise HTTPException(401, "Please sign in.")
    return user


@router.put("/account/details")
async def update_details(body: DetailsIn, user: dict | None = Depends(current_user)):
    u = _need(user)
    vals = {"name": sec.clean_text(body.name, "your name", 80, required=True),
            "occupation": sec.clean_text(body.occupation, "occupation", 80),
            "organisation": sec.clean_text(body.organisation, "organisation", 120),
            "city": sec.clean_text(body.city, "city", 60)}
    with db.engine().begin() as c:
        c.execute(update(db.users).where(db.users.c.id == u["id"]).values(**vals))
        return public(_get(c, u["id"]))


@router.put("/account/password")
async def change_password(body: PasswordIn, request: Request, user: dict | None = Depends(current_user),
                          sg_session: str | None = Cookie(default=None)):
    u = _need(user)
    sec.limit_auth(request)
    if u["provider"] != "email":
        raise HTTPException(400, "Only email accounts have a password.")
    if not sec.verify_password(body.current_password, u.get("password_hash")):
        raise HTTPException(401, "Your current password is not correct.")
    sec.check_password(body.new_password, u["email"], u.get("name") or "")
    with db.engine().begin() as c:
        c.execute(update(db.users).where(db.users.c.id == u["id"]).values(password_hash=sec.hash_password(body.new_password)))
        # every other device must sign in again with the new password
        c.execute(delete(db.sessions).where(db.sessions.c.user_id == u["id"],
                                            db.sessions.c.token_hash != _hash(sg_session or "")))
    db.audit("password_changed", "", u["id"])
    return {"ok": True}


@router.put("/account/settings")
async def update_settings(body: SettingsIn, user: dict | None = Depends(current_user)):
    u = _need(user)
    if body.language not in ("auto", "en", "ur") or body.answer_length not in ("short", "normal", "detailed"):
        raise HTTPException(400, "Invalid setting.")
    with db.engine().begin() as c:
        c.execute(update(db.users).where(db.users.c.id == u["id"]).values(settings=body.model_dump()))
        return public(_get(c, u["id"]))


@router.post("/account/signout-everywhere")
async def signout_everywhere(response: Response, user: dict | None = Depends(current_user)):
    u = _need(user)
    with db.engine().begin() as c:
        n = c.execute(delete(db.sessions).where(db.sessions.c.user_id == u["id"])).rowcount
    response.delete_cookie(COOKIE, path="/")
    db.audit("signout_all", f"{n} sessions", u["id"])
    return {"sessions_ended": n}


@router.get("/account/export")
async def export_data(user: dict | None = Depends(current_user)):
    """Everything we hold about the user, as one JSON file (right of access)."""
    u = _need(user)
    from .module1.workspaces import current_workspace, my_workspaces
    ws = current_workspace(u)
    with db.engine().connect() as c:
        prof = c.execute(select(db.profiles).where(db.profiles.c.user_id == (ws["id"] if ws else u["id"]))).first()
        steps = c.execute(select(db.startup_profile).where(db.startup_profile.c.workspace_id == ws["id"])).first() if ws else None
        convs = [dict(r._mapping) for r in c.execute(select(db.conversations).where(db.conversations.c.user_id == u["id"]))]
        ids = [x["id"] for x in convs]
        msgs = [dict(r._mapping) for r in c.execute(select(db.messages).where(db.messages.c.conversation_id.in_(ids)))] if ids else []
        qs = [dict(r._mapping) for r in c.execute(select(db.query_log.c.created_at, db.query_log.c.question,
                                                        db.query_log.c.answer, db.query_log.c.confidence_label)
                                                 .where(db.query_log.c.user_id == u["id"]))]
    return {"exported_at": db.now(), "account": public(u),
            "startup_profile": dict(prof._mapping) if prof else None,
            "onboarding_answers": dict(steps._mapping) if steps else None,
            "workspaces": [{"name": w["name"], "role": w["role"], "plan": w["plan"], "joined_at": w["joined_at"]}
                           for w in my_workspaces(u["id"])],
            "conversations": convs, "messages": msgs, "questions": qs}


@router.delete("/account/history")
async def clear_history(user: dict | None = Depends(current_user)):
    u = _need(user)
    with db.engine().begin() as c:
        ids = [r.id for r in c.execute(select(db.conversations.c.id).where(db.conversations.c.user_id == u["id"]))]
        if ids:
            c.execute(delete(db.messages).where(db.messages.c.conversation_id.in_(ids)))
        c.execute(delete(db.conversations).where(db.conversations.c.user_id == u["id"]))
        n = c.execute(delete(db.query_log).where(db.query_log.c.user_id == u["id"])).rowcount
    from .agents import orchestrator
    orchestrator.MEMORY.load()
    db.audit("history_cleared", f"{n} questions", u["id"])
    return {"questions_removed": n, "conversations_removed": len(ids)}


@router.delete("/auth/account")
async def delete_account(body: DeleteIn, response: Response, user: dict | None = Depends(current_user)):
    """Permanently deletes the account and everything linked to it."""
    u = _need(user)
    if body.confirm.strip().upper() != "DELETE":
        raise HTTPException(400, "Type DELETE to confirm.")
    if u["provider"] == "email" and not sec.verify_password(body.password, u.get("password_hash")):
        raise HTTPException(401, "Your password is not correct.")
    # Module 1: the only admin of a shared workspace must hand admin over first; a workspace where the
    # user is the only member is deleted with the account
    from .module1.workspaces import delete_workspace_data, my_workspaces
    alone, blocked = [], []
    with db.engine().connect() as c:
        for w in my_workspaces(u["id"]):
            others = c.execute(select(db.memberships.c.user_id, db.memberships.c.role).where(
                db.memberships.c.workspace_id == w["id"], db.memberships.c.user_id != u["id"])).all()
            if not others:
                alone.append(w["id"])
            elif w["role"] == "admin" and not any(o.role == "admin" for o in others):
                blocked.append(w["name"])
    if blocked:
        raise HTTPException(400, f"You are the only admin of {', '.join(blocked)}. Make another member admin "
                                 "(Team page) before deleting your account.")
    for wid in alone:
        delete_workspace_data(wid)
    with db.engine().begin() as c:
        c.execute(delete(db.memberships).where(db.memberships.c.user_id == u["id"]))
        ids = [r.id for r in c.execute(select(db.conversations.c.id).where(db.conversations.c.user_id == u["id"]))]
        if ids:
            c.execute(delete(db.messages).where(db.messages.c.conversation_id.in_(ids)))
        c.execute(delete(db.conversations).where(db.conversations.c.user_id == u["id"]))
        n_q = c.execute(delete(db.query_log).where(db.query_log.c.user_id == u["id"])).rowcount
        c.execute(delete(db.profiles).where(db.profiles.c.user_id == u["id"]))
        c.execute(delete(db.checklists).where(db.checklists.c.user_id == u["id"]))
        c.execute(delete(db.sessions).where(db.sessions.c.user_id == u["id"]))
        c.execute(delete(db.users).where(db.users.c.id == u["id"]))
    response.delete_cookie(COOKIE, path="/")
    from .agents import orchestrator
    orchestrator.MEMORY.load()          # their questions must not be reused as cached answers
    db.audit("account_deleted", f"{n_q} questions removed")
    return {"deleted": True, "questions_removed": n_q}


# ------------------------------------------------------------------ devices (sessions)
@router.get("/account/sessions")
async def list_sessions(user: dict | None = Depends(current_user), sg_session: str | None = Cookie(default=None)):
    u = _need(user)
    mine = _hash(sg_session or "")
    with db.engine().connect() as c:
        rows = c.execute(select(db.sessions).where(db.sessions.c.user_id == u["id"], db.sessions.c.expires_at > db.now())
                         .order_by(db.sessions.c.last_seen.desc())).all()
    return [{"id": r.public_id, "device": r.device or "Unknown device", "signed_in": r.created_at,
             "last_active": r.last_seen or r.created_at, "current": r.token_hash == mine} for r in rows]


@router.delete("/account/sessions/{public_id}")
async def end_session(public_id: str, user: dict | None = Depends(current_user)):
    u = _need(user)
    with db.engine().begin() as c:
        n = c.execute(delete(db.sessions).where(db.sessions.c.user_id == u["id"],
                                                db.sessions.c.public_id == public_id)).rowcount
    if not n:
        raise HTTPException(404, "That device is already signed out.")
    db.audit("session_ended", public_id, u["id"])
    return {"ok": True}


# ------------------------------------------------------------------ two-step verification
class CodeIn(BaseModel):
    code: str = Field(max_length=12)


class DisableIn(BaseModel):
    password: str = Field(max_length=128)
    code: str = Field(max_length=12)


def _email_account(u: dict) -> None:
    if u["provider"] != "email":
        raise HTTPException(400, "Two-step verification is for email accounts. Google accounts use Google's own "
                                 "2-Step Verification; demo accounts cannot turn it on.")


@router.post("/account/2fa/setup")
async def twofa_setup(user: dict | None = Depends(current_user)):
    """Creates a new secret (not active until a code from the app is confirmed)."""
    u = _need(user)
    _email_account(u)
    if u.get("totp_enabled"):
        raise HTTPException(400, "Two-step verification is already on.")
    secret = sec.new_totp_secret()
    with db.engine().begin() as c:
        c.execute(update(db.users).where(db.users.c.id == u["id"]).values(totp_secret=sec.encrypt(secret)))
    return {"secret": secret, "otpauth_url": sec.otpauth_url(secret, u["email"])}


@router.post("/account/2fa/enable")
async def twofa_enable(body: CodeIn, request: Request, user: dict | None = Depends(current_user)):
    u = _need(user)
    sec.limit_auth(request)
    _email_account(u)
    if not sec.verify_totp(sec.decrypt(u.get("totp_secret") or ""), body.code):
        raise HTTPException(400, "That code is not right. Check the time on your phone and type the newest code.")
    codes, hashes = sec.new_backup_codes()
    with db.engine().begin() as c:
        c.execute(update(db.users).where(db.users.c.id == u["id"]).values(totp_enabled=True, backup_codes=hashes))
    db.audit("two_step_on", "", u["id"])
    return {"enabled": True, "backup_codes": codes}


@router.post("/account/2fa/disable")
async def twofa_disable(body: DisableIn, request: Request, user: dict | None = Depends(current_user)):
    u = _need(user)
    sec.limit_auth(request)
    if not sec.verify_password(body.password, u.get("password_hash")):
        raise HTTPException(401, "Your password is not correct.")
    with db.engine().begin() as c:
        if not _second_step_ok(c, u, body.code):
            raise HTTPException(401, "That code is not right.")
        c.execute(update(db.users).where(db.users.c.id == u["id"])
                  .values(totp_enabled=False, totp_secret=None, backup_codes=None))
    db.audit("two_step_off", "", u["id"])
    return {"enabled": False}


@router.get("/account/activity")
async def account_activity(user: dict | None = Depends(current_user)):
    """The user's own security events: sign-ins, failed codes, password and setting changes."""
    u = _need(user)
    with db.engine().connect() as c:
        rows = c.execute(select(db.audit_log).where(db.audit_log.c.user_id == u["id"])
                         .order_by(db.audit_log.c.id.desc()).limit(30)).all()
    names = {"signin": "Signed in", "signup": "Account created", "signin_failed": "Failed sign-in", "account_locked": "Account locked after wrong attempts",
             "password_changed": "Password changed", "two_step_on": "Two-step verification turned on",
             "two_step_off": "Two-step verification turned off", "backup_code_used": "Backup code used",
             "session_ended": "Device signed out", "signout_all": "Signed out everywhere",
             "history_cleared": "Chat history cleared", "profile_saved": "Startup profile saved",
             "api_keys_changed": "AI keys changed", "email_verified": "Email confirmed",
             "password_reset": "Password reset by email", "password_reset_requested": "Password reset email sent",
             "language_changed": "Language changed", "workspace_created": "Workspace created",
             "invite_accepted": "Joined a workspace", "profile_edited": "Startup profile edited",
             "blocked_text": "Text refused by the content filter"}
    return [{"at": r.at, "event": names.get(r.action, r.action.replace("_", " ").capitalize()),
             "detail": r.detail if r.action in ("signin", "signup") else ""} for r in rows]


# ------------------------------------------------------------------ admin: user management (role-based access)
class RoleIn(BaseModel):
    role: str


@router.get("/admin/users")
async def admin_users(admin=Depends(require_admin)):
    with db.engine().connect() as c:
        rows = c.execute(select(db.users.c.id, db.users.c.name, db.users.c.email, db.users.c.provider, db.users.c.role,
                                db.users.c.occupation, db.users.c.created_at, db.users.c.last_login)
                         .order_by(db.users.c.created_at)).all()
        done = {r.user_id for r in c.execute(select(db.profiles.c.user_id).where(db.profiles.c.completed.is_(True)))}
        # profiles belong to workspaces since Module 1: a member of a profiled workspace counts as onboarded
        done |= {r.user_id for r in c.execute(select(db.memberships.c.user_id).where(db.memberships.c.workspace_id.in_(done)))} if done else set()
    return [{**dict(r._mapping), "email": "" if r.provider == "demo" else r.email, "onboarded": r.id in done}
            for r in rows]


@router.put("/admin/users/{uid}/role")
async def admin_set_role(uid: str, body: RoleIn, admin=Depends(require_admin)):
    if body.role not in ("admin", "founder"):
        raise HTTPException(400, "Role must be admin or founder.")
    with db.engine().begin() as c:
        u = c.execute(select(db.users).where(db.users.c.id == uid)).first()
        if not u:
            raise HTTPException(404, "User not found.")
        if u.provider == "demo" and body.role == "admin":
            raise HTTPException(400, "A demo account cannot be an admin.")
        admins = c.execute(select(func.count()).select_from(db.users).where(db.users.c.role == "admin")).scalar()
        if u.role == "admin" and body.role != "admin" and admins <= 1:
            raise HTTPException(400, "There must always be at least one admin.")
        c.execute(update(db.users).where(db.users.c.id == uid).values(role=body.role))
    db.audit("role_changed", f"{uid[:8]} -> {body.role}", admin["id"])
    return {"ok": True}


# ------------------------------------------------------------------ Module 1: email confirmation and password reset
class TokenIn(BaseModel):
    token: str = Field(max_length=300)


class EmailIn(BaseModel):
    email: str = Field(max_length=254)


class ResetIn(BaseModel):
    token: str = Field(max_length=300)
    password: str = Field(max_length=128)


class LanguageIn(BaseModel):
    language: str = Field(max_length=4)


@router.post("/auth/verify")
async def verify_email(body: TokenIn, request: Request, response: Response):
    """The link in the confirmation email. It works for 3 days; after it, the person signs in normally."""
    from .module1 import tokens
    sec.limit_auth(request)
    uid, reason = tokens.read(body.token, "verify")
    with db.engine().begin() as c:
        row = c.execute(select(db.users).where(db.users.c.id == uid)).first() if uid else None
        if not row or (reason != "expired" and not tokens.state_ok(reason, row.email)):
            raise HTTPException(400, "This confirmation link is not valid. Sign in and use \"Resend email\".")
        if reason == "expired" and row.email_verified is False:
            raise HTTPException(400, "This confirmation link has expired. Use \"Resend email\" to get a new one.")
        already = row.email_verified is not False
        c.execute(update(db.users).where(db.users.c.id == uid).values(email_verified=True))
    if not already:
        db.audit("email_verified", "", uid)
    return {"verified": True, "already": already, "email": row.email}


@router.post("/auth/resend-verification")
async def resend_verification(body: EmailIn, request: Request):
    """Always answers the same way, so nobody can use it to find out which emails have accounts."""
    sec.limit_auth(request)
    email = sec.check_email(body.email)
    with db.engine().connect() as c:
        row = c.execute(select(db.users).where(db.users.c.email == email)).first()
    if row and row.provider == "email" and row.email_verified is False:
        _send_verification(dict(row._mapping))
    return {"ok": True, "message": "If that account is waiting for confirmation, a new email is on its way."}


@router.post("/auth/forgot")
async def forgot_password(body: EmailIn, request: Request):
    from .module1 import emailer, tokens
    sec.limit_auth(request)
    email = sec.check_email(body.email)
    with db.engine().connect() as c:
        row = c.execute(select(db.users).where(db.users.c.email == email)).first()
    if row and row.provider == "email" and row.is_active is not False:
        token = tokens.make("reset", row.id, settings.reset_link_minutes, row.password_hash or "")
        emailer.send("reset", email, row.language or "en", name=row.name, link=emailer.link("reset", token),
                     minutes=settings.reset_link_minutes)
        db.audit("password_reset_requested", "", row.id)
    return {"ok": True, "message": "If an account uses that email, a reset link is on its way. It works for 1 hour."}


@router.post("/auth/reset")
async def reset_password(body: ResetIn, request: Request):
    """New password from the emailed link. The link works once: changing the password invalidates it."""
    from .module1 import tokens
    sec.limit_auth(request)
    uid, reason = tokens.read(body.token, "reset")
    with db.engine().connect() as c:
        row = c.execute(select(db.users).where(db.users.c.id == uid)).first() if uid else None
    if reason == "expired":
        raise HTTPException(400, "This reset link has expired (links work for 1 hour). Ask for a new one.")
    if not row or not tokens.state_ok(reason, row.password_hash or ""):
        raise HTTPException(400, "This reset link is not valid or was already used. Ask for a new one.")
    sec.check_password(body.password, row.email, row.name or "")
    with db.engine().begin() as c:
        # the email link proves the address, so it also counts as confirming it
        c.execute(update(db.users).where(db.users.c.id == uid).values(
            password_hash=sec.hash_password(body.password), failed_logins=0, locked_until=None, email_verified=True))
        c.execute(delete(db.sessions).where(db.sessions.c.user_id == uid))     # every device signs in again
    db.audit("password_reset", "", uid)
    return {"ok": True}


@router.put("/account/language")
async def set_language(body: LanguageIn, user: dict | None = Depends(current_user)):
    """Page language (English or Urdu, right to left). Emails use it too."""
    u = _need(user)
    if body.language not in ("en", "ur"):
        raise HTTPException(400, "Language must be en or ur.")
    with db.engine().begin() as c:
        c.execute(update(db.users).where(db.users.c.id == u["id"]).values(language=body.language))
    db.audit("language_changed", body.language, u["id"])
    return {"language": body.language}
