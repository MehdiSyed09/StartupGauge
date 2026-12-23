"""Sign up, sign in (password, Google, demo), who am I, sign out."""
from __future__ import annotations

import datetime as dt
import secrets

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update

from .. import security as sec
from ..config import settings
from ..store import db
from .sessions import COOKIE, current_user, hash_token, is_admin_email, load_user, new_user, public, start_session
from .recovery import send_verification
from .twofactor import CODE_NEEDED, second_step_ok

router = APIRouter(prefix="/api", tags=["accounts"])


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
        from ..module1.workspaces import _invite_status, find_invite
        inv, _ws = find_invite(body.invite_token)
        invited = bool(inv and _invite_status(inv) == "open" and inv.email.lower() == email)
    must_verify = settings.email_verification == "mandatory" and not invited
    with db.engine().begin() as c:
        if c.execute(select(db.users.c.id).where(db.users.c.email == email)).first():
            raise HTTPException(409, "An account with this email already exists. Please sign in instead.")
        # Module 1, step 11: super admins sign in with a long password (the first real account becomes the super admin)
        first = not c.execute(select(func.count()).select_from(db.users).where(db.users.c.provider != "demo")).scalar()
        if (first or is_admin_email(email)) and len(body.password) < SUPER_ADMIN_MIN:
            raise HTTPException(400, f"This first account becomes the super admin, so it needs a long password: "
                                     f"at least {SUPER_ADMIN_MIN} characters.")
        uid = new_user(c, email=email, name=name, provider="email", provider_sub=email,
                        password_hash=sec.hash_password(body.password), email_verified=not must_verify, language=lang,
                        occupation=sec.clean_text(body.occupation, "occupation", 80),
                        organisation=sec.clean_text(body.organisation, "organisation", 120))
        user = load_user(c, uid)
    db.audit("signup", "email", uid)
    db.usage("signup", None)
    if must_verify:
        send_verification(user)
        return {**public(user), "verify_needed": True}
    sess = start_session(response, request, uid)
    if invited:
        from ..module1.workspaces import accept_invite
        accept_invite(body.invite_token, {**user, "_session": sess})
    return public(user)


SUPER_ADMIN_MIN = 14
VERIFY_FIRST = "Please confirm your email first. Open the link we sent you, or use \"Resend email\"."
DEACTIVATED = "This account has been deactivated. Contact the StartupGauge team."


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
        elif u.get("totp_enabled") and not second_step_ok(c, u, body.code, events):
            error = fail("wrong two-step code", "That code is not right. Use the current 6-digit code or one of your backup codes.")
        else:
            c.execute(update(db.users).where(db.users.c.id == u["id"]).values(failed_logins=0, locked_until=None))
    for action, detail, uid in events:
        db.audit(action, detail, uid)
    if error:
        raise error
    start_session(response, request, u["id"], body.remember)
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
            uid = new_user(c, email=email, name=info.get("name") or email, picture=info.get("picture"),
                            provider="google", provider_sub=info["sub"])
            db.usage("signup", None)
        user = load_user(c, uid)
    start_session(response, request, uid)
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
        uid = new_user(c, email=f"demo-{secrets.token_hex(4)}@demo.startupgauge.local", name=name, provider="demo",
                        provider_sub="demo", occupation=occupation,
                        organisation=sec.clean_text(body.organisation, "organisation", 120),
                        city=sec.clean_text(body.city, "city", 60))
        user = load_user(c, uid)
    start_session(response, request, uid)
    db.audit("signup", "demo", uid)
    db.usage("signup", None)
    return public(user)


@router.get("/auth/me")
async def me(user: dict | None = Depends(current_user)):
    if not user:
        raise HTTPException(401, "Not signed in.")
    from ..module1.workspaces import current_workspace, my_workspaces, ws_public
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
            c.execute(delete(db.sessions).where(db.sessions.c.token_hash == hash_token(sg_session)))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}
