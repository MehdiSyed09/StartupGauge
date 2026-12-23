"""A person's own account: details, password, settings, devices, activity, export and deletion."""
from __future__ import annotations


from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update

from .. import security as sec
from ..store import db
from .sessions import COOKIE, current_user, hash_token, load_user, need, public

router = APIRouter(prefix="/api", tags=["accounts"])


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


class LanguageIn(BaseModel):
    language: str = Field(max_length=4)


@router.put("/account/details")
async def update_details(body: DetailsIn, user: dict | None = Depends(current_user)):
    u = need(user)
    vals = {"name": sec.clean_text(body.name, "your name", 80, required=True),
            "occupation": sec.clean_text(body.occupation, "occupation", 80),
            "organisation": sec.clean_text(body.organisation, "organisation", 120),
            "city": sec.clean_text(body.city, "city", 60)}
    with db.engine().begin() as c:
        c.execute(update(db.users).where(db.users.c.id == u["id"]).values(**vals))
        return public(load_user(c, u["id"]))


@router.put("/account/password")
async def change_password(body: PasswordIn, request: Request, user: dict | None = Depends(current_user),
                          sg_session: str | None = Cookie(default=None)):
    u = need(user)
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
                                            db.sessions.c.token_hash != hash_token(sg_session or "")))
    db.audit("password_changed", "", u["id"])
    return {"ok": True}


@router.put("/account/settings")
async def update_settings(body: SettingsIn, user: dict | None = Depends(current_user)):
    u = need(user)
    if body.language not in ("auto", "en", "ur") or body.answer_length not in ("short", "normal", "detailed"):
        raise HTTPException(400, "Invalid setting.")
    with db.engine().begin() as c:
        c.execute(update(db.users).where(db.users.c.id == u["id"]).values(settings=body.model_dump()))
        return public(load_user(c, u["id"]))


@router.post("/account/signout-everywhere")
async def signout_everywhere(response: Response, user: dict | None = Depends(current_user)):
    u = need(user)
    with db.engine().begin() as c:
        n = c.execute(delete(db.sessions).where(db.sessions.c.user_id == u["id"])).rowcount
    response.delete_cookie(COOKIE, path="/")
    db.audit("signout_all", f"{n} sessions", u["id"])
    return {"sessions_ended": n}


@router.get("/account/export")
async def export_data(user: dict | None = Depends(current_user)):
    """Everything we hold about the user, as one JSON file (right of access)."""
    u = need(user)
    from ..module1.workspaces import current_workspace, my_workspaces
    ws = current_workspace(u)
    with db.engine().connect() as c:
        prof = c.execute(select(db.profiles).where(db.profiles.c.user_id == (ws["id"] if ws else u["id"]))).first()
        steps = c.execute(select(db.startup_profile).where(db.startup_profile.c.workspace_id == ws["id"])).first() if ws else None
        # answers may quote an organization's private files: those of organizations the person has left stay there
        mine = [w["id"] for w in my_workspaces(u["id"])]
        convs = [dict(r._mapping) for r in c.execute(select(db.conversations).where(
            db.conversations.c.user_id == u["id"],
            db.conversations.c.workspace_id.is_(None) | db.conversations.c.workspace_id.in_(mine)))]
        ids = [x["id"] for x in convs]
        msgs = [dict(r._mapping) for r in c.execute(select(db.messages).where(db.messages.c.conversation_id.in_(ids)))] if ids else []
        qs = [dict(r._mapping) for r in c.execute(select(db.query_log.c.created_at, db.query_log.c.question,
                                                        db.query_log.c.answer, db.query_log.c.confidence_label)
                                                 .where(db.query_log.c.user_id == u["id"],
                                                        db.query_log.c.workspace_id.is_(None) | db.query_log.c.workspace_id.in_(mine)))]
    return {"exported_at": db.now(), "account": public(u),
            "startup_profile": dict(prof._mapping) if prof else None,
            "onboarding_answers": dict(steps._mapping) if steps else None,
            "workspaces": [{"name": w["name"], "role": w["role"], "plan": w["plan"], "joined_at": w["joined_at"]}
                           for w in my_workspaces(u["id"])],
            "conversations": convs, "messages": msgs, "questions": qs}


@router.delete("/account/history")
async def clear_history(user: dict | None = Depends(current_user)):
    u = need(user)
    with db.engine().begin() as c:
        ids = [r.id for r in c.execute(select(db.conversations.c.id).where(db.conversations.c.user_id == u["id"]))]
        if ids:
            c.execute(delete(db.messages).where(db.messages.c.conversation_id.in_(ids)))
        c.execute(delete(db.conversations).where(db.conversations.c.user_id == u["id"]))
        n = c.execute(delete(db.query_log).where(db.query_log.c.user_id == u["id"])).rowcount
    from ..agents import orchestrator
    orchestrator.MEMORY.load()
    db.audit("history_cleared", f"{n} questions", u["id"])
    return {"questions_removed": n, "conversations_removed": len(ids)}


@router.delete("/auth/account")
async def delete_account(body: DeleteIn, response: Response, user: dict | None = Depends(current_user)):
    """Permanently deletes the account and everything linked to it."""
    u = need(user)
    if body.confirm.strip().upper() != "DELETE":
        raise HTTPException(400, "Type DELETE to confirm.")
    if u["provider"] == "email" and not sec.verify_password(body.password, u.get("password_hash")):
        raise HTTPException(401, "Your password is not correct.")
    # Module 1: the only admin of a shared workspace must hand admin over first; a workspace where the
    # user is the only member is deleted with the account
    from ..module1.workspaces import delete_workspace_data, my_workspaces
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
    from ..agents import orchestrator
    orchestrator.MEMORY.load()          # their questions must not be reused as cached answers
    db.audit("account_deleted", f"{n_q} questions removed")
    return {"deleted": True, "questions_removed": n_q}


@router.get("/account/sessions")
async def list_sessions(user: dict | None = Depends(current_user), sg_session: str | None = Cookie(default=None)):
    u = need(user)
    mine = hash_token(sg_session or "")
    with db.engine().connect() as c:
        rows = c.execute(select(db.sessions).where(db.sessions.c.user_id == u["id"], db.sessions.c.expires_at > db.now())
                         .order_by(db.sessions.c.last_seen.desc())).all()
    return [{"id": r.public_id, "device": r.device or "Unknown device", "signed_in": r.created_at,
             "last_active": r.last_seen or r.created_at, "current": r.token_hash == mine} for r in rows]


@router.delete("/account/sessions/{public_id}")
async def end_session(public_id: str, user: dict | None = Depends(current_user)):
    u = need(user)
    with db.engine().begin() as c:
        n = c.execute(delete(db.sessions).where(db.sessions.c.user_id == u["id"],
                                                db.sessions.c.public_id == public_id)).rowcount
    if not n:
        raise HTTPException(404, "That device is already signed out.")
    db.audit("session_ended", public_id, u["id"])
    return {"ok": True}


@router.get("/account/activity")
async def account_activity(user: dict | None = Depends(current_user)):
    """The user's own security events: sign-ins, failed codes, password and setting changes."""
    u = need(user)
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


@router.put("/account/language")
async def set_language(body: LanguageIn, user: dict | None = Depends(current_user)):
    """Page language (English or Urdu, right to left). Emails use it too."""
    u = need(user)
    if body.language not in ("en", "ur"):
        raise HTTPException(400, "Language must be en or ur.")
    with db.engine().begin() as c:
        c.execute(update(db.users).where(db.users.c.id == u["id"]).values(language=body.language))
    db.audit("language_changed", body.language, u["id"])
    return {"language": body.language}
