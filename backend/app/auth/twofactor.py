"""Two-step verification with an authenticator app."""
from __future__ import annotations

import hashlib

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import update

from .. import security as sec
from ..store import db
from .sessions import current_user, need

router = APIRouter(prefix="/api", tags=["accounts"])


class CodeIn(BaseModel):
    code: str = Field(max_length=12)


class DisableIn(BaseModel):
    password: str = Field(max_length=128)
    code: str = Field(max_length=12)


def _email_account(u: dict) -> None:
    if u["provider"] != "email":
        raise HTTPException(400, "Two-step verification is for email accounts. Google accounts use Google's own "
                                 "2-Step Verification; demo accounts cannot turn it on.")


CODE_NEEDED = "Enter the 6-digit code from your authenticator app."


def second_step_ok(c, u: dict, code: str, events: list | None = None) -> bool:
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


@router.post("/account/2fa/setup")
async def twofa_setup(user: dict | None = Depends(current_user)):
    """Creates a new secret (not active until a code from the app is confirmed)."""
    u = need(user)
    _email_account(u)
    if u.get("totp_enabled"):
        raise HTTPException(400, "Two-step verification is already on.")
    secret = sec.new_totp_secret()
    with db.engine().begin() as c:
        c.execute(update(db.users).where(db.users.c.id == u["id"]).values(totp_secret=sec.encrypt(secret)))
    return {"secret": secret, "otpauth_url": sec.otpauth_url(secret, u["email"])}


@router.post("/account/2fa/enable")
async def twofa_enable(body: CodeIn, request: Request, user: dict | None = Depends(current_user)):
    u = need(user)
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
    u = need(user)
    sec.limit_auth(request)
    if not sec.verify_password(body.password, u.get("password_hash")):
        raise HTTPException(401, "Your password is not correct.")
    with db.engine().begin() as c:
        if not second_step_ok(c, u, body.code):
            raise HTTPException(401, "That code is not right.")
        c.execute(update(db.users).where(db.users.c.id == u["id"])
                  .values(totp_enabled=False, totp_secret=None, backup_codes=None))
    db.audit("two_step_off", "", u["id"])
    return {"enabled": False}
