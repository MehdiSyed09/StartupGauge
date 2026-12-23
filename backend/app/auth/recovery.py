"""Email confirmation and password reset."""
from __future__ import annotations


from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update

from .. import security as sec
from ..config import settings
from ..store import db

router = APIRouter(prefix="/api", tags=["accounts"])


class TokenIn(BaseModel):
    token: str = Field(max_length=300)


class EmailIn(BaseModel):
    email: str = Field(max_length=254)


class ResetIn(BaseModel):
    token: str = Field(max_length=300)
    password: str = Field(max_length=128)


def send_verification(u: dict) -> None:
    from ..module1 import emailer, tokens
    token = tokens.make("verify", u["id"], settings.verify_link_days * 1440, u["email"])
    emailer.send("verify", u["email"], u.get("language") or "en", name=u["name"],
                 link=emailer.link("verify", token), days=settings.verify_link_days)


@router.post("/auth/verify")
async def verify_email(body: TokenIn, request: Request, response: Response):
    """The link in the confirmation email. It works for 3 days; after it, the person signs in normally."""
    from ..module1 import tokens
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
        send_verification(dict(row._mapping))
    return {"ok": True, "message": "If that account is waiting for confirmation, a new email is on its way."}


@router.post("/auth/forgot")
async def forgot_password(body: EmailIn, request: Request):
    from ..module1 import emailer, tokens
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
    from ..module1 import tokens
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
