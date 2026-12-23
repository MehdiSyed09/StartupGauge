"""Workspaces, roles, members, invitations and plans (Module 1, steps 6, 7 and 8).

A workspace is one startup. Every startup record (profile, checklist, files, usage) carries the
workspace_id, and every query filters by it: a record is never loaded by its ID alone.

Who can do what (the guide's permission table):
    action                                   member      admin   super admin (our global admin)
    use chat, view profile, recommendations  yes         yes     yes, any workspace, read only
    edit startup profile, upload files       yes         yes     no
    delete an upload                         own only    yes     yes
    invite or remove members, change roles   no          yes     yes
    change plan, rename or delete workspace  no          yes     yes
    see workspace analytics                  no          yes     yes, all workspaces
    question quality (problem questions)     no          own     yes, all workspaces; only the super admin
                                                                 changes shared parts (router, test set)
    add documents to the organization        setting     yes     no (creates organizations instead)
    blocked words, plans, users, audit log   no          no      yes (console)
    experiments, evaluation, system, KB      no          no      yes
"""
from __future__ import annotations

import datetime as dt
import hashlib
import re
import secrets
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import and_, delete, func, insert, select, update

from .. import security as sec
from ..auth import current_user
from ..config import settings
from ..store import db
from . import emailer, plans as P
from .moderation import require_clean

router = APIRouter(prefix="/api", tags=["workspaces"])
DENIED = "Permission denied. Only a workspace admin can do this."
NOT_FOUND = "Not found."


# ------------------------------------------------------------------ helpers used by every feature
def need_user(user: dict | None) -> dict:
    if not user:
        raise HTTPException(401, "Please sign in.")
    return user


def is_super(user: dict) -> bool:
    return user.get("role") == "admin"


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "startup"
    return f"{s}-{secrets.token_hex(2)}"


def my_workspaces(user_id: str) -> list[dict]:
    with db.engine().connect() as c:
        rows = c.execute(select(db.workspaces, db.memberships.c.role, db.memberships.c.joined_at)
                         .join(db.memberships, db.memberships.c.workspace_id == db.workspaces.c.id)
                         .where(db.memberships.c.user_id == user_id)
                         .order_by(db.memberships.c.joined_at)).all()
    return [dict(r._mapping) for r in rows]


def get_workspace(ws_id: str | None) -> dict | None:
    if not ws_id:
        return None
    with db.engine().connect() as c:
        r = c.execute(select(db.workspaces).where(db.workspaces.c.id == ws_id)).first()
    return dict(r._mapping) if r else None


def role_in(ws: dict, user: dict) -> str | None:
    """admin | member (from the membership), super (our global admin, not a member), or None."""
    with db.engine().connect() as c:
        r = c.execute(select(db.memberships.c.role).where(db.memberships.c.workspace_id == ws["id"],
                                                         db.memberships.c.user_id == user["id"])).first()
    if r:
        return r.role
    return "super" if is_super(user) else None


def set_session_workspace(user: dict, ws_id: str | None) -> None:
    if user.get("_session"):
        with db.engine().begin() as c:
            c.execute(update(db.sessions).where(db.sessions.c.token_hash == user["_session"]).values(workspace_id=ws_id))
    user["_workspace"] = ws_id


def current_workspace(user: dict | None) -> dict | None:
    """The middleware step of the guide: the workspace chosen in this session, if the user may use it;
    otherwise their first workspace; otherwise None (the app then shows "Create your workspace")."""
    if not user:
        return None
    chosen = get_workspace(user.get("_workspace"))
    if chosen and chosen.get("is_active") is not False:
        role = role_in(chosen, user)
        if role:
            return {**chosen, "my_role": role}
    for ws in my_workspaces(user["id"]):
        if ws.get("is_active") is not False:
            if ws["id"] != user.get("_workspace"):
                set_session_workspace(user, ws["id"])
            return {**ws, "my_role": ws["role"]}
    return None


def create_workspace(user: dict, name: str, plan: str = "free") -> dict:
    name = sec.clean_text(name, "the startup name", 80, required=True)
    require_clean(name, "workspace_name", user["id"])
    if plan not in {p["key"] for p in P.all_plans()}:
        raise HTTPException(400, "Unknown plan.")
    first = not my_workspaces(user["id"])
    wid = str(uuid.uuid4())
    with db.engine().begin() as c:
        c.execute(insert(db.workspaces).values(id=wid, name=name, slug=slugify(name), plan=plan, created_by=user["id"],
                                               created_at=db.now(), is_active=True))
        c.execute(insert(db.memberships).values(workspace_id=wid, user_id=user["id"], role="admin", joined_at=db.now()))
        if first:
            # a profile made before workspaces existed moves into the user's first workspace (nothing is lost)
            c.execute(update(db.profiles).where(db.profiles.c.user_id == user["id"]).values(user_id=wid))
            c.execute(update(db.checklists).where(db.checklists.c.user_id == user["id"]).values(user_id=wid))
    if first:
        from ..profile import steps
        steps.adopt_legacy(wid)
    set_session_workspace(user, wid)
    db.audit("workspace_created", name, user["id"], "workspace", wid, wid, {"plan": plan})
    return {**get_workspace(wid), "my_role": "admin"}


def need_workspace(user: dict | None, auto: bool = True) -> dict:
    """Every startup feature runs inside a workspace. API clients and accounts from before Module 1 get a
    workspace made for them on first use; the app itself asks the person to create one first."""
    u = need_user(user)
    ws = current_workspace(u)
    if ws:
        return ws
    if auto and not any(w.get("is_active") is False for w in my_workspaces(u["id"])):
        return create_workspace(u, f"{(u.get('organisation') or u.get('name') or 'My').strip()[:60]} startup")
    raise HTTPException(409, "Create a workspace first." if not my_workspaces(u["id"])
                        else "This workspace has been deactivated by the StartupGauge team.")


def need_member(user: dict | None, write: bool = False) -> dict:
    ws = need_workspace(user)
    if write and ws["my_role"] == "super":
        raise HTTPException(403, "The super admin can view this workspace but not change its profile or files.")
    return ws


def need_admin(user: dict | None) -> dict:
    ws = need_workspace(user)
    if ws["my_role"] not in ("admin", "super"):
        raise HTTPException(403, DENIED)
    return ws


def _admins(c, ws_id: str) -> int:
    return c.execute(select(func.count()).select_from(db.memberships)
                     .where(db.memberships.c.workspace_id == ws_id, db.memberships.c.role == "admin")).scalar()


def usage_summary(ws: dict) -> dict:
    plan = P.plan_of(ws)
    n = P.counts(ws["id"])
    return {"plan": plan, "questions_used": n["questions"], "members": n["members"], "open_invites": n["open_invites"],
            "uploads": n["uploads"], "resets_on": P.next_month().isoformat()}


def ws_public(ws: dict) -> dict:
    return {"id": ws["id"], "name": ws["name"], "slug": ws.get("slug"), "plan": ws.get("plan"),
            "role": ws.get("my_role") or ws.get("role"), "created_at": ws.get("created_at"),
            "is_active": ws.get("is_active") is not False,
            "members_can_upload": (ws.get("settings") or {}).get("members_can_upload", True) is not False}


def delete_workspace_data(ws_id: str) -> None:
    """Removes a workspace and everything that belongs to it (files from disk too). Usage counts stay,
    because they hold no names or text and keep the platform totals right."""
    with db.engine().begin() as c:
        c.execute(delete(db.memberships).where(db.memberships.c.workspace_id == ws_id))
        c.execute(delete(db.invitations).where(db.invitations.c.workspace_id == ws_id))
        c.execute(delete(db.uploaded_file).where(db.uploaded_file.c.workspace_id == ws_id))
        c.execute(delete(db.org_chunks).where(db.org_chunks.c.workspace_id == ws_id))
        chats = select(db.conversations.c.id).where(db.conversations.c.workspace_id == ws_id)      # they may quote its files
        c.execute(delete(db.messages).where(db.messages.c.conversation_id.in_(chats)))
        c.execute(delete(db.conversations).where(db.conversations.c.workspace_id == ws_id))
        c.execute(delete(db.query_log).where(db.query_log.c.workspace_id == ws_id))
        c.execute(delete(db.startup_profile).where(db.startup_profile.c.workspace_id == ws_id))
        c.execute(delete(db.investor_preferences).where(db.investor_preferences.c.workspace_id == ws_id))
        c.execute(delete(db.profiles).where(db.profiles.c.user_id == ws_id))
        c.execute(delete(db.checklists).where(db.checklists.c.user_id == ws_id))
        c.execute(update(db.sessions).where(db.sessions.c.workspace_id == ws_id).values(workspace_id=None))
        c.execute(delete(db.workspaces).where(db.workspaces.c.id == ws_id))
    shutil.rmtree(Path(settings.private_media_dir) / ws_id, ignore_errors=True)
    from .. import orgkb
    orgkb.invalidate(ws_id)


# ------------------------------------------------------------------ request bodies
class CreateIn(BaseModel):
    name: str = Field(max_length=80)
    plan: str = Field(default="free", max_length=16)


class RenameIn(BaseModel):
    name: str = Field(max_length=80)


class PlanIn(BaseModel):
    plan: str = Field(max_length=16)


class ConfirmIn(BaseModel):
    confirm_name: str = Field(max_length=80)


class RoleIn(BaseModel):
    role: str = Field(max_length=8)


class InviteIn(BaseModel):
    email: str = Field(max_length=254)
    role: str = Field(default="member", max_length=8)


# ------------------------------------------------------------------ workspaces
@router.get("/plans")
async def list_plans():
    return P.all_plans()


@router.get("/workspaces")
async def list_workspaces(user: dict | None = Depends(current_user)):
    u = need_user(user)
    cur = current_workspace(u)
    return {"current": cur["id"] if cur else None,
            "workspaces": [ws_public({**w, "my_role": w["role"]}) for w in my_workspaces(u["id"])]}


@router.post("/workspaces")
async def create(body: CreateIn, user: dict | None = Depends(current_user)):
    u = need_user(user)
    if len(my_workspaces(u["id"])) >= 10:
        raise HTTPException(400, "You can belong to at most 10 workspaces.")
    ws = create_workspace(u, body.name, body.plan)
    return {**ws_public(ws), "usage": usage_summary(ws)}


@router.post("/workspaces/{ws_id}/switch")
async def switch(ws_id: str, user: dict | None = Depends(current_user)):
    u = need_user(user)
    ws = get_workspace(ws_id)
    role = role_in(ws, u) if ws else None
    if not ws or not role:
        raise HTTPException(404, NOT_FOUND)
    if ws.get("is_active") is False and role != "super":
        raise HTTPException(409, "This workspace has been deactivated by the StartupGauge team.")
    set_session_workspace(u, ws_id)
    return ws_public({**ws, "my_role": role})


@router.get("/workspace")
async def workspace_detail(user: dict | None = Depends(current_user)):
    ws = need_workspace(user, auto=False)
    return {**ws_public(ws), "usage": usage_summary(ws)}


@router.put("/workspace")
async def rename(body: RenameIn, user: dict | None = Depends(current_user)):
    ws = need_admin(user)
    name = sec.clean_text(body.name, "the workspace name", 80, required=True)
    require_clean(name, "workspace_name", user["id"], ws["id"])
    with db.engine().begin() as c:
        c.execute(update(db.workspaces).where(db.workspaces.c.id == ws["id"]).values(name=name))
    db.audit("workspace_renamed", name, user["id"], "workspace", ws["id"], ws["id"], {"old": ws["name"], "new": name})
    return ws_public({**ws, "name": name})


class WsSettingsIn(BaseModel):
    members_can_upload: bool


@router.put("/workspace/settings")
async def workspace_settings(body: WsSettingsIn, user: dict | None = Depends(current_user)):
    """Who may add documents to the organization's knowledge base: everyone, or admins only."""
    ws = need_admin(user)
    new = {**(ws.get("settings") or {}), "members_can_upload": body.members_can_upload}
    with db.engine().begin() as c:
        c.execute(update(db.workspaces).where(db.workspaces.c.id == ws["id"]).values(settings=new))
    db.audit("workspace_settings", f"members_can_upload={body.members_can_upload}", user["id"], "workspace",
             ws["id"], ws["id"], new)
    return ws_public({**ws, "settings": new})


@router.put("/workspace/plan")
async def change_plan(body: PlanIn, user: dict | None = Depends(current_user)):
    """No payment is taken (demo mode). A downgrade is blocked while the workspace has more members
    than the new plan allows."""
    ws = need_admin(user)
    new = next((p for p in P.all_plans() if p["key"] == body.plan), None)
    if not new:
        raise HTTPException(400, "Unknown plan.")
    n = P.counts(ws["id"])
    if n["members"] > new["max_members"]:
        extra = n["members"] - new["max_members"]
        raise HTTPException(400, f"The {new['name']} plan allows {new['max_members']} member"
                                 f"{'s' if new['max_members'] != 1 else ''}. Remove {extra} member{'s' if extra != 1 else ''} first.")
    with db.engine().begin() as c:
        c.execute(update(db.workspaces).where(db.workspaces.c.id == ws["id"]).values(plan=new["key"]))
    db.audit("plan_changed", f"{ws.get('plan')} -> {new['key']}", user["id"], "workspace", ws["id"], ws["id"],
             {"old": ws.get("plan"), "new": new["key"]})
    ws["plan"] = new["key"]
    return {**ws_public(ws), "usage": usage_summary(ws),
            "note": "Demo mode: no payment taken." if new["price_pkr"] else ""}


@router.delete("/workspace")
async def delete_ws(body: ConfirmIn, user: dict | None = Depends(current_user)):
    ws = need_admin(user)
    if body.confirm_name.strip() != ws["name"]:
        raise HTTPException(400, "Type the workspace name exactly to confirm.")
    delete_workspace_data(ws["id"])
    db.audit("workspace_deleted", ws["name"], user["id"], "workspace", ws["id"], ws["id"])
    set_session_workspace(user, None)
    return {"deleted": True}


# ------------------------------------------------------------------ members
@router.get("/workspace/members")
async def members(user: dict | None = Depends(current_user)):
    ws = need_admin(user)
    with db.engine().connect() as c:
        rows = c.execute(select(db.memberships, db.users.c.name, db.users.c.email, db.users.c.provider)
                         .join(db.users, db.users.c.id == db.memberships.c.user_id)
                         .where(db.memberships.c.workspace_id == ws["id"]).order_by(db.memberships.c.joined_at)).all()
    return [{"user_id": r.user_id, "name": r.name, "email": "" if r.provider == "demo" else r.email, "role": r.role,
             "joined_at": r.joined_at, "me": r.user_id == user["id"]} for r in rows]


@router.put("/workspace/members/{member_id}/role")
async def set_member_role(member_id: str, body: RoleIn, user: dict | None = Depends(current_user)):
    ws = need_admin(user)
    if body.role not in ("admin", "member"):
        raise HTTPException(400, "Role must be admin or member.")
    with db.engine().begin() as c:
        m = c.execute(select(db.memberships).where(db.memberships.c.workspace_id == ws["id"],
                                                   db.memberships.c.user_id == member_id)).first()
        if not m:
            raise HTTPException(404, NOT_FOUND)
        if m.role == "admin" and body.role == "member" and _admins(c, ws["id"]) <= 1:
            raise HTTPException(400, "The last admin cannot be made a member. Make someone else admin first.")
        c.execute(update(db.memberships).where(db.memberships.c.id == m.id).values(role=body.role))
    db.audit("member_role_changed", f"{m.role} -> {body.role}", user["id"], "membership", member_id, ws["id"],
             {"old": m.role, "new": body.role})
    return {"ok": True}


@router.delete("/workspace/members/{member_id}")
async def remove_member(member_id: str, user: dict | None = Depends(current_user)):
    ws = need_admin(user)
    with db.engine().begin() as c:
        m = c.execute(select(db.memberships).where(db.memberships.c.workspace_id == ws["id"],
                                                   db.memberships.c.user_id == member_id)).first()
        if not m:
            raise HTTPException(404, NOT_FOUND)
        if m.role == "admin" and _admins(c, ws["id"]) <= 1:
            raise HTTPException(400, "The last admin cannot be removed. Make someone else admin first.")
        c.execute(delete(db.memberships).where(db.memberships.c.id == m.id))
        c.execute(update(db.sessions).where(db.sessions.c.user_id == member_id, db.sessions.c.workspace_id == ws["id"])
                  .values(workspace_id=None))
    db.audit("member_removed", "", user["id"], "membership", member_id, ws["id"])
    return {"ok": True}


@router.post("/workspace/leave")
async def leave(user: dict | None = Depends(current_user)):
    ws = need_workspace(user, auto=False)
    if ws["my_role"] == "super":
        raise HTTPException(400, "You are not a member of this workspace.")
    with db.engine().begin() as c:
        if ws["my_role"] == "admin" and _admins(c, ws["id"]) <= 1:
            raise HTTPException(400, "You are the last admin. Make someone else admin before you leave.")
        c.execute(delete(db.memberships).where(db.memberships.c.workspace_id == ws["id"],
                                               db.memberships.c.user_id == user["id"]))
    db.audit("member_left", "", user["id"], "membership", user["id"], ws["id"])
    set_session_workspace(user, None)
    return {"ok": True}


# ------------------------------------------------------------------ invitations
def _hash(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def _invite_status(inv) -> str:
    if inv.revoked:
        return "revoked"
    if inv.accepted_at:
        return "used"
    if inv.expires_at < db.now():
        return "expired"
    return "open"


def _send_invite(ws: dict, inv_email: str, role: str, token: str, inviter: dict) -> None:
    with db.engine().connect() as c:
        r = c.execute(select(db.users.c.language).where(db.users.c.email == inv_email)).first()
    emailer.send("invite", inv_email, (r.language if r else None) or inviter.get("language") or "en",
                 inviter=inviter.get("name") or "A teammate", workspace=ws["name"], role=role,
                 link=emailer.link("invite", token), days=settings.invite_days)


def create_organization(owner: dict, name: str, plan: str, admin_email: str) -> dict:
    """Super admin: a new organization (workspace) and an email invite for its first admin. The super
    admin does not become a member; the admin accepts the invite, adds the documents, then the team."""
    name = sec.clean_text(name, "the organization name", 80, required=True)
    require_clean(name, "workspace_name", owner["id"])
    email = sec.check_email(admin_email)
    if plan not in {p["key"] for p in P.all_plans()}:
        raise HTTPException(400, "Unknown plan.")
    wid = str(uuid.uuid4())
    token = secrets.token_urlsafe(32)
    exp = (dt.datetime.now() + dt.timedelta(days=settings.invite_days)).isoformat(timespec="seconds")
    with db.engine().begin() as c:
        c.execute(insert(db.workspaces).values(id=wid, name=name, slug=slugify(name), plan=plan, created_by=owner["id"],
                                               created_at=db.now(), is_active=True,
                                               settings={"members_can_upload": False}))
        iid = c.execute(insert(db.invitations).values(workspace_id=wid, email=email, role="admin", token=_hash(token),
                                                      invited_by=owner["id"], created_at=db.now(), expires_at=exp,
                                                      revoked=False)).inserted_primary_key[0]
    ws = get_workspace(wid)
    _send_invite(ws, email, "admin", token, owner)
    db.audit("organization_created", name, owner["id"], "workspace", wid, wid, {"plan": plan, "admin_invite": iid})
    db.usage("invite", wid)
    return {**ws_public({**ws, "my_role": "super"}), "admin_email": email, "invite_expires": exp}


@router.get("/workspace/invites")
async def list_invites(user: dict | None = Depends(current_user)):
    ws = need_admin(user)
    with db.engine().connect() as c:
        rows = c.execute(select(db.invitations).where(db.invitations.c.workspace_id == ws["id"])
                         .order_by(db.invitations.c.id.desc()).limit(100)).all()
    return [{"id": r.id, "email": r.email, "role": r.role, "sent": r.created_at, "expires": r.expires_at,
             "status": _invite_status(r)} for r in rows]


@router.post("/workspace/invites")
async def invite(body: InviteIn, request: Request, user: dict | None = Depends(current_user)):
    ws = need_admin(user)
    email = sec.check_email(body.email)
    if body.role not in ("admin", "member"):
        raise HTTPException(400, "Role must be admin or member.")
    since = (dt.datetime.now() - dt.timedelta(days=1)).isoformat(timespec="seconds")
    with db.engine().connect() as c:
        sent_today = c.execute(select(func.count()).select_from(db.invitations).where(
            db.invitations.c.workspace_id == ws["id"], db.invitations.c.created_at >= since)).scalar()
        already = c.execute(select(db.memberships.c.id).join(db.users, db.users.c.id == db.memberships.c.user_id)
                            .where(db.memberships.c.workspace_id == ws["id"], db.users.c.email == email)).first()
        open_inv = c.execute(select(db.invitations.c.id).where(
            db.invitations.c.workspace_id == ws["id"], db.invitations.c.email == email,
            db.invitations.c.accepted_at.is_(None), db.invitations.c.revoked.is_not(True),
            db.invitations.c.expires_at > db.now())).first()
    if sent_today >= settings.invites_per_day:
        raise HTTPException(429, f"At most {settings.invites_per_day} invites per workspace per day. Try again tomorrow.")
    if already:
        raise HTTPException(409, "This person is already a member of the workspace.")
    if open_inv:
        raise HTTPException(409, "There is already an open invite for this email. Use Resend instead.")
    P.enforce(ws, "member")
    token = secrets.token_urlsafe(32)
    exp = (dt.datetime.now() + dt.timedelta(days=settings.invite_days)).isoformat(timespec="seconds")
    with db.engine().begin() as c:
        iid = c.execute(insert(db.invitations).values(workspace_id=ws["id"], email=email, role=body.role, token=_hash(token),
                                                      invited_by=user["id"], created_at=db.now(), expires_at=exp,
                                                      revoked=False)).inserted_primary_key[0]
    _send_invite(ws, email, body.role, token, user)
    db.audit("invite_sent", body.role, user["id"], "invite", str(iid), ws["id"])
    db.usage("invite", ws["id"])
    return {"id": iid, "email": email, "role": body.role, "expires": exp, "status": "open"}


@router.post("/workspace/invites/{iid}/resend")
async def resend_invite(iid: int, user: dict | None = Depends(current_user)):
    """A fresh link with a fresh 7 days; the old link stops working."""
    ws = need_admin(user)
    with db.engine().begin() as c:
        inv = c.execute(select(db.invitations).where(db.invitations.c.id == iid,
                                                     db.invitations.c.workspace_id == ws["id"])).first()
        if not inv:
            raise HTTPException(404, NOT_FOUND)
        if inv.accepted_at or inv.revoked:
            raise HTTPException(400, "This invite was already used or revoked. Send a new invite.")
        token = secrets.token_urlsafe(32)
        exp = (dt.datetime.now() + dt.timedelta(days=settings.invite_days)).isoformat(timespec="seconds")
        c.execute(update(db.invitations).where(db.invitations.c.id == iid).values(token=_hash(token), expires_at=exp))
    _send_invite(ws, inv.email, inv.role, token, user)
    db.audit("invite_resent", "", user["id"], "invite", str(iid), ws["id"])
    return {"ok": True, "expires": exp}


@router.delete("/workspace/invites/{iid}")
async def revoke_invite(iid: int, user: dict | None = Depends(current_user)):
    ws = need_admin(user)
    with db.engine().begin() as c:
        n = c.execute(update(db.invitations).where(db.invitations.c.id == iid, db.invitations.c.workspace_id == ws["id"],
                                                   db.invitations.c.accepted_at.is_(None))
                      .values(revoked=True)).rowcount
    if not n:
        raise HTTPException(404, NOT_FOUND)
    db.audit("invite_revoked", "", user["id"], "invite", str(iid), ws["id"])
    return {"ok": True}


def find_invite(token: str):
    with db.engine().connect() as c:
        inv = c.execute(select(db.invitations).where(db.invitations.c.token == _hash(token or ""))).first()
        ws = c.execute(select(db.workspaces).where(db.workspaces.c.id == inv.workspace_id)).first() if inv else None
    return inv, (dict(ws._mapping) if ws else None)


INVITE_MESSAGES = {
    "expired": "This invite has expired. Ask the workspace admin to send you a new invite.",
    "revoked": "This invite was cancelled. Ask the workspace admin to send you a new invite.",
    "used": "This invite has already been used. Ask the workspace admin for a new invite if you need one.",
    "missing": "This invite link is not valid. Ask the workspace admin to send you a new invite.",
    "wrong_email": "This invite was sent to another email. Sign in with the email the invite was sent to.",
}


@router.get("/invites/{token}")
async def invite_info(token: str, user: dict | None = Depends(current_user)):
    inv, ws = find_invite(token)
    if not inv or not ws:
        return {"status": "missing", "message": INVITE_MESSAGES["missing"]}
    status = _invite_status(inv)
    if status == "open" and ws.get("is_active") is False:
        status = "revoked"
    out = {"status": status, "workspace": ws["name"], "role": inv.role, "email": inv.email,
           "message": INVITE_MESSAGES.get(status, "")}
    if status == "open" and user:
        out["signed_in_as"] = user["email"]
        if user["email"].lower() != inv.email.lower():
            out.update(status="wrong_email", message=INVITE_MESSAGES["wrong_email"])
    return out


def accept_invite(token: str, user: dict) -> dict:
    inv, ws = find_invite(token)
    if not inv or not ws:
        raise HTTPException(400, INVITE_MESSAGES["missing"])
    status = _invite_status(inv)
    if status != "open" or ws.get("is_active") is False:
        raise HTTPException(400, INVITE_MESSAGES.get(status, INVITE_MESSAGES["revoked"]))
    if user["email"].lower() != inv.email.lower():
        raise HTTPException(403, INVITE_MESSAGES["wrong_email"])
    plan = P.plan_of(ws)
    with db.engine().begin() as c:
        existing = c.execute(select(db.memberships.c.id).where(db.memberships.c.workspace_id == ws["id"],
                                                               db.memberships.c.user_id == user["id"])).first()
        n = c.execute(select(func.count()).select_from(db.memberships)
                      .where(db.memberships.c.workspace_id == ws["id"])).scalar()
        if not existing and n >= plan["max_members"]:
            raise HTTPException(402, f"This workspace is full on the {plan['name']} plan. Ask its admin to upgrade.")
        # the update only succeeds once, so two clicks at the same moment cannot both join
        done = c.execute(update(db.invitations).where(and_(db.invitations.c.id == inv.id,
                                                           db.invitations.c.accepted_at.is_(None)))
                         .values(accepted_at=db.now(), accepted_by=user["id"])).rowcount
        if not done:
            raise HTTPException(400, INVITE_MESSAGES["used"])
        if not existing:
            c.execute(insert(db.memberships).values(workspace_id=ws["id"], user_id=user["id"], role=inv.role,
                                                    invited_by=inv.invited_by, joined_at=db.now()))
        if user.get("email_verified") is False:
            c.execute(update(db.users).where(db.users.c.id == user["id"]).values(email_verified=True))
    set_session_workspace(user, ws["id"])
    db.audit("invite_accepted", inv.role, user["id"], "invite", str(inv.id), ws["id"])
    return ws_public({**ws, "my_role": inv.role})


@router.post("/invites/{token}/accept")
async def accept(token: str, user: dict | None = Depends(current_user)):
    u = need_user(user)
    return accept_invite(token, u)
