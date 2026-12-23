"""Super admin: the list of accounts and their role."""
from __future__ import annotations


from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, update

from ..store import db
from .sessions import require_admin

router = APIRouter(prefix="/api", tags=["accounts"])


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
