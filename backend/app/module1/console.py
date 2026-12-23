"""Super admin console and analytics (Module 1, step 11).

  /api/console/...     only for the super admin (our global admin role): totals, users, workspaces,
                       plans, blocked words, audit log, platform analytics. Usage events and the audit
                       log are read only here: there is no endpoint that edits history.
  /api/analytics/...   one workspace's charts, for that workspace's admins (and the super admin).
Platform analytics show workspace IDs, never names or emails. Every chart can be downloaded as CSV,
which later feeds the Power BI dashboard.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
from collections import Counter, defaultdict

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import and_, delete, func, insert, or_, select, update

from ..auth import current_user, require_admin
from ..security import plain_cell
from ..store import db
from . import plans as P
from .moderation import clear_cache, normalise
from .workspaces import get_workspace, need_admin, usage_summary

router = APIRouter(prefix="/api", tags=["console"])


def _days_ago(n: int) -> str:
    return (dt.datetime.now() - dt.timedelta(days=n)).isoformat(timespec="seconds")


def _week(ts: str) -> str:
    d = dt.date.fromisoformat(ts[:10])
    return (d - dt.timedelta(days=d.weekday())).isoformat()


def _weeks(n: int = 12) -> list[str]:
    today = dt.date.today()
    start = today - dt.timedelta(days=today.weekday())
    return [(start - dt.timedelta(weeks=i)).isoformat() for i in range(n - 1, -1, -1)]


def _csv(name: str, header: list[str], rows: list[list]) -> Response:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows([plain_cell(v) for v in r] for r in rows)
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


# ------------------------------------------------------------------ workspace analytics
ROUTE_LABELS = ("Greeting", "Out of scope", "Live data", "Not allowed")


def workspace_analytics(ws: dict) -> dict:
    days = [(dt.date.today() - dt.timedelta(days=i)).isoformat() for i in range(29, -1, -1)]
    with db.engine().connect() as c:
        q = c.execute(select(db.usage_event.c.created_at).where(
            db.usage_event.c.workspace_id == ws["id"], db.usage_event.c.event_type == "question",
            db.usage_event.c.created_at >= days[0])).all()
        members = c.execute(select(db.memberships.c.user_id, db.users.c.name, db.memberships.c.role)
                            .join(db.users, db.users.c.id == db.memberships.c.user_id)
                            .where(db.memberships.c.workspace_id == ws["id"])).all()
        ids = [m.user_id for m in members]
        logins = Counter(r.user_id for r in c.execute(select(db.audit_log.c.user_id).where(
            db.audit_log.c.action == "signin", db.audit_log.c.user_id.in_(ids), db.audit_log.c.at >= days[0]))) if ids else Counter()
        routes = Counter()
        # questions asked in this workspace; older rows (before organizations) by its members
        mine = or_(db.query_log.c.workspace_id == ws["id"],
                   and_(db.query_log.c.workspace_id.is_(None), db.query_log.c.user_id.in_(ids or ["-"])))
        for r in c.execute(select(db.query_log.c.confidence_label, db.query_log.c.abstained).where(
                mine, db.query_log.c.created_at >= days[0])):
            lab = r.confidence_label or ""
            routes[lab if lab in ROUTE_LABELS else ("Startup question, not in documents" if r.abstained
                                                     else "Startup question, answered")] += 1
        files = Counter(r.status for r in c.execute(select(db.uploaded_file.c.status)
                                                    .where(db.uploaded_file.c.workspace_id == ws["id"])))
    per_day = Counter(r.created_at[:10] for r in q)
    u = usage_summary(ws)
    plan = u["plan"]
    return {
        "workspace": {"id": ws["id"], "name": ws["name"], "plan": plan["name"]},
        "questions_per_day": [{"day": d, "questions": per_day.get(d, 0)} for d in days],
        "usage_vs_limits": [
            {"item": "Questions this month", "used": u["questions_used"], "limit": plan["max_questions_per_month"]},
            {"item": "Members", "used": u["members"], "limit": plan["max_members"]},
            {"item": "Uploaded files", "used": u["uploads"], "limit": plan["max_uploads"]}],
        "member_logins": [{"member": m.name, "role": m.role, "logins_30_days": logins.get(m.user_id, 0)} for m in members],
        "uploads_by_status": [{"status": s, "files": files.get(s, 0)} for s in ("stored", "processing", "ready", "failed")],
        "message_routes": [{"route": k, "messages": routes.get(k, 0)} for k in
                           ("Startup question, answered", "Startup question, not in documents") + ROUTE_LABELS],
    }


@router.get("/analytics")
async def analytics(workspace_id: str | None = None, user: dict | None = Depends(current_user)):
    ws = _analytics_ws(workspace_id, user)
    return workspace_analytics(ws)


def _analytics_ws(workspace_id: str | None, user: dict | None) -> dict:
    if workspace_id and user and user.get("role") == "admin":          # super admin: any workspace
        ws = get_workspace(workspace_id)
        if not ws:
            raise HTTPException(404, "Not found.")
        return ws
    return need_admin(user)


@router.get("/analytics/csv/{chart}")
async def analytics_csv(chart: str, workspace_id: str | None = None, user: dict | None = Depends(current_user)):
    a = workspace_analytics(_analytics_ws(workspace_id, user))
    if chart not in ("questions_per_day", "usage_vs_limits", "member_logins", "uploads_by_status", "message_routes"):
        raise HTTPException(404, "Unknown chart.")
    rows = a[chart]
    return _csv(f"startupgauge_{chart}", list(rows[0].keys()) if rows else ["empty"], [list(r.values()) for r in rows])


# ------------------------------------------------------------------ console: totals and platform analytics
@router.get("/console/summary")
async def summary(_admin=Depends(require_admin)):
    week, month = _days_ago(7), P.month_start()
    with db.engine().connect() as c:
        def count(t, *where):
            return c.execute(select(func.count()).select_from(t).where(*where)).scalar()
        active = c.execute(select(func.count(func.distinct(db.usage_event.c.workspace_id))).where(
            db.usage_event.c.created_at >= month, db.usage_event.c.workspace_id.is_not(None))).scalar()
        return {"users": count(db.users, db.users.c.provider.is_not(None)),
                "workspaces": count(db.workspaces, db.workspaces.c.id.is_not(None)),
                "signups_this_week": count(db.usage_event, db.usage_event.c.event_type == "signup",
                                           db.usage_event.c.created_at >= week),
                "active_workspaces_this_month": active,
                "blocked_attempts_this_week": count(db.audit_log, db.audit_log.c.action == "blocked_text",
                                                    db.audit_log.c.at >= week),
                "questions_this_month": count(db.usage_event, db.usage_event.c.event_type == "question",
                                              db.usage_event.c.created_at >= month)}


def platform_analytics() -> dict:
    weeks = _weeks(12)
    with db.engine().connect() as c:
        ev = c.execute(select(db.usage_event.c.event_type, db.usage_event.c.workspace_id, db.usage_event.c.created_at)
                       .where(db.usage_event.c.created_at >= weeks[0])).all()
        blocked = c.execute(select(db.audit_log.c.at).where(db.audit_log.c.action == "blocked_text",
                                                            db.audit_log.c.at >= weeks[0])).all()
        wss = c.execute(select(db.workspaces.c.id, db.workspaces.c.plan, db.workspaces.c.is_active)).all()
    signups, active, blk = Counter(), defaultdict(set), Counter()
    for e in ev:
        w = _week(e.created_at)
        if e.event_type == "signup":
            signups[w] += 1
        if e.workspace_id:
            active[w].add(e.workspace_id)
    for b in blocked:
        blk[_week(b.at)] += 1
    month = P.month_start()
    q_month = Counter(e.workspace_id for e in ev if e.event_type == "question" and e.created_at >= month and e.workspace_id)
    plan_mix = Counter(w.plan or "free" for w in wss)
    n_ws = len(wss) or 1
    return {
        "signups_per_week": [{"week": w, "signups": signups.get(w, 0)} for w in weeks],
        "active_workspaces_per_week": [{"week": w, "active_workspaces": len(active.get(w, ()))} for w in weeks],
        "plan_mix": [{"plan": p["name"], "workspaces": plan_mix.get(p["key"], 0)} for p in P.all_plans()],
        "blocked_attempts_per_week": [{"week": w, "blocked": blk.get(w, 0)} for w in weeks],
        "avg_questions_per_workspace_this_month": round(sum(q_month.get(w.id, 0) for w in wss) / n_ws, 1),
        "workspaces": [{"workspace_id": w.id[:8], "plan": w.plan, "active": w.is_active is not False,
                        "questions_this_month": q_month.get(w.id, 0)} for w in wss],
    }


@router.get("/console/analytics")
async def console_analytics(_admin=Depends(require_admin)):
    return platform_analytics()


@router.get("/console/analytics/csv/{chart}")
async def console_csv(chart: str, _admin=Depends(require_admin)):
    a = platform_analytics()
    if chart not in a or not isinstance(a[chart], list):
        raise HTTPException(404, "Unknown chart.")
    rows = a[chart]
    return _csv(f"startupgauge_platform_{chart}", list(rows[0].keys()) if rows else ["empty"], [list(r.values()) for r in rows])


# ------------------------------------------------------------------ console: users
@router.get("/console/users")
async def console_users(q: str = "", active: str = "", joined_from: str = "", _admin=Depends(require_admin)):
    with db.engine().connect() as c:
        stmt = select(db.users.c.id, db.users.c.email, db.users.c.name, db.users.c.provider, db.users.c.role,
                      db.users.c.is_active, db.users.c.email_verified, db.users.c.created_at, db.users.c.last_login)
        if q.strip():
            stmt = stmt.where(or_(db.users.c.email.ilike(f"%{q.strip()}%"), db.users.c.name.ilike(f"%{q.strip()}%")))
        if joined_from:
            stmt = stmt.where(db.users.c.created_at >= joined_from[:10])
        if active in ("yes", "no"):
            stmt = stmt.where(db.users.c.is_active.is_not(False) if active == "yes" else db.users.c.is_active.is_(False))
        rows = c.execute(stmt.order_by(db.users.c.created_at.desc()).limit(200)).all()
        n_ws = Counter(r.user_id for r in c.execute(select(db.memberships.c.user_id)))
    return [{**dict(r._mapping), "is_active": r.is_active is not False, "email_verified": r.email_verified is not False,
             "workspaces": n_ws.get(r.id, 0)} for r in rows]


class ActiveIn(BaseModel):
    active: bool


@router.put("/console/users/{uid}/active")
async def set_user_active(uid: str, body: ActiveIn, admin=Depends(require_admin)):
    if uid == admin["id"] and not body.active:
        raise HTTPException(400, "You cannot deactivate your own account.")
    with db.engine().begin() as c:
        n = c.execute(update(db.users).where(db.users.c.id == uid).values(is_active=body.active)).rowcount
        if not body.active:
            c.execute(delete(db.sessions).where(db.sessions.c.user_id == uid))     # signed out everywhere
    if not n:
        raise HTTPException(404, "Not found.")
    db.audit("user_activated" if body.active else "user_deactivated", "", admin["id"], "user", uid)
    return {"ok": True}


# ------------------------------------------------------------------ console: workspaces
@router.get("/console/workspaces")
async def console_workspaces(plan: str = "", q: str = "", _admin=Depends(require_admin)):
    with db.engine().connect() as c:
        stmt = select(db.workspaces)
        if plan:
            stmt = stmt.where(db.workspaces.c.plan == plan)
        if q.strip():
            stmt = stmt.where(db.workspaces.c.name.ilike(f"%{q.strip()}%"))
        rows = c.execute(stmt.order_by(db.workspaces.c.created_at.desc()).limit(200)).all()
    out = []
    for r in rows:
        n = P.counts(r.id)
        out.append({"id": r.id, "name": r.name, "plan": r.plan, "created_at": r.created_at,
                    "is_active": r.is_active is not False, **n})
    return out


class OrgIn(BaseModel):
    name: str = Field(max_length=80)
    plan: str = Field(default="team", max_length=16)
    admin_email: str = Field(max_length=254)


@router.post("/console/workspaces")
async def create_org(body: OrgIn, admin=Depends(require_admin)):
    """Super admin: create an organization and invite its admin (Sir's flow: super admin -> admin -> team)."""
    from .workspaces import create_organization
    return create_organization(admin, body.name, body.plan, body.admin_email)


@router.get("/console/org-documents")
async def org_documents(_admin=Depends(require_admin)):
    """Every organization's knowledge base at a glance: files by status, passages, re-index progress."""
    from .. import orgkb
    with db.engine().connect() as c:
        rows = c.execute(select(db.workspaces.c.id, db.workspaces.c.name, db.uploaded_file.c.status,
                                func.count().label("n"), func.coalesce(func.sum(db.uploaded_file.c.n_passages), 0).label("p"))
                         .join(db.uploaded_file, db.uploaded_file.c.workspace_id == db.workspaces.c.id)
                         .group_by(db.workspaces.c.id, db.workspaces.c.name, db.uploaded_file.c.status)).all()
    per: dict[str, dict] = {}
    for r in rows:
        d = per.setdefault(r.id, {"workspace_id": r.id, "name": r.name, "ready": 0, "failed": 0, "waiting": 0, "passages": 0})
        d["ready" if r.status == "ready" else "failed" if r.status == "failed" else "waiting"] += r.n
        d["passages"] += int(r.p or 0)
    return {**orgkb.status_summary(), "organizations": sorted(per.values(), key=lambda d: d["name"].lower())}


@router.post("/console/org-documents/reindex")
async def org_reindex(admin=Depends(require_admin)):
    """Roll an update out to everyone: every organization's files are read, chunked and embedded again
    with the current pipeline, in the background."""
    from .. import orgkb
    if orgkb.PROGRESS["running"]:
        raise HTTPException(409, "A re-index is already running.")
    n = orgkb.reindex_all()
    db.audit("org_documents_reindexed", f"{n} files", admin["id"], "system", None, None)
    return {"queued": n}


@router.put("/console/workspaces/{ws_id}/active")
async def set_ws_active(ws_id: str, body: ActiveIn, admin=Depends(require_admin)):
    with db.engine().begin() as c:
        n = c.execute(update(db.workspaces).where(db.workspaces.c.id == ws_id).values(is_active=body.active)).rowcount
    if not n:
        raise HTTPException(404, "Not found.")
    db.audit("workspace_activated" if body.active else "workspace_deactivated", "", admin["id"], "workspace", ws_id, ws_id)
    return {"ok": True}


@router.post("/console/workspaces/{ws_id}/revoke-invites")
async def revoke_all(ws_id: str, admin=Depends(require_admin)):
    with db.engine().begin() as c:
        n = c.execute(update(db.invitations).where(db.invitations.c.workspace_id == ws_id,
                                                   db.invitations.c.accepted_at.is_(None),
                                                   db.invitations.c.revoked.is_not(True)).values(revoked=True)).rowcount
    db.audit("invites_revoked_all", f"{n} invites", admin["id"], "workspace", ws_id, ws_id)
    return {"revoked": n}


# ------------------------------------------------------------------ console: memberships, invitations, uploads (search lists)
@router.get("/console/memberships")
async def console_memberships(q: str = "", role: str = "", _admin=Depends(require_admin)):
    with db.engine().connect() as c:
        stmt = (select(db.memberships, db.users.c.email, db.users.c.provider, db.workspaces.c.name.label("workspace"))
                .join(db.users, db.users.c.id == db.memberships.c.user_id)
                .join(db.workspaces, db.workspaces.c.id == db.memberships.c.workspace_id))
        if q.strip():
            stmt = stmt.where(or_(db.users.c.email.ilike(f"%{q.strip()}%"), db.workspaces.c.name.ilike(f"%{q.strip()}%")))
        if role in ("admin", "member"):
            stmt = stmt.where(db.memberships.c.role == role)
        rows = c.execute(stmt.order_by(db.memberships.c.joined_at.desc()).limit(300)).all()
    return [{"workspace": r.workspace, "workspace_id": r.workspace_id, "email": "demo account" if r.provider == "demo" else r.email,
             "role": r.role, "joined_at": r.joined_at} for r in rows]


@router.get("/console/invitations")
async def console_invitations(status: str = "", q: str = "", _admin=Depends(require_admin)):
    from .workspaces import _invite_status
    with db.engine().connect() as c:
        stmt = (select(db.invitations, db.workspaces.c.name.label("workspace"))
                .join(db.workspaces, db.workspaces.c.id == db.invitations.c.workspace_id))
        if q.strip():
            stmt = stmt.where(or_(db.invitations.c.email.ilike(f"%{q.strip()}%"), db.workspaces.c.name.ilike(f"%{q.strip()}%")))
        rows = c.execute(stmt.order_by(db.invitations.c.id.desc()).limit(300)).all()
    out = [{"id": r.id, "workspace": r.workspace, "email": r.email, "role": r.role, "sent": r.created_at,
            "expires": r.expires_at, "status": _invite_status(r)} for r in rows]
    return [x for x in out if not status or x["status"] == status]


@router.get("/console/uploads")
async def console_uploads(status: str = "", _admin=Depends(require_admin)):
    """File details only (name, size, type, status); the super admin downloads nothing from here."""
    with db.engine().connect() as c:
        stmt = (select(db.uploaded_file, db.workspaces.c.name.label("workspace"))
                .join(db.workspaces, db.workspaces.c.id == db.uploaded_file.c.workspace_id))
        if status:
            stmt = stmt.where(db.uploaded_file.c.status == status)
        rows = c.execute(stmt.order_by(db.uploaded_file.c.created_at.desc()).limit(300)).all()
    return [{"id": r.id, "workspace": r.workspace, "name": r.original_name, "type": r.file_type, "size_bytes": r.size_bytes,
             "status": r.status, "created_at": r.created_at} for r in rows]


# ------------------------------------------------------------------ console: plans
class PlanEditIn(BaseModel):
    price_pkr: int = Field(ge=0, le=10_000_000)
    max_members: int = Field(ge=1, le=1000)
    max_questions_per_month: int = Field(ge=0, le=1_000_000)
    max_uploads: int = Field(ge=0, le=100_000)
    max_upload_mb: int = Field(ge=1, le=100)


@router.put("/console/plans/{key}")
async def edit_plan(key: str, body: PlanEditIn, admin=Depends(require_admin)):
    with db.engine().begin() as c:
        old = c.execute(select(db.plans).where(db.plans.c.key == key)).first()
        if not old:
            raise HTTPException(404, "Not found.")
        c.execute(update(db.plans).where(db.plans.c.key == key).values(**body.model_dump()))
    db.audit("plan_limits_changed", key, admin["id"], "plan", key, None,
             {"old": {k: getattr(old, k) for k in body.model_dump()}, "new": body.model_dump()})
    return {"ok": True}


# ------------------------------------------------------------------ console: blocked words
class TermIn(BaseModel):
    term: str = Field(min_length=2, max_length=80)
    language: str = Field(default="en", max_length=4)


@router.get("/console/blocked-terms")
async def list_terms(_admin=Depends(require_admin)):
    with db.engine().connect() as c:
        rows = c.execute(select(db.blocked_term).order_by(db.blocked_term.c.language, db.blocked_term.c.term)).all()
    return [{**dict(r._mapping), "is_active": r.is_active is not False} for r in rows]


@router.post("/console/blocked-terms")
async def add_term(body: TermIn, admin=Depends(require_admin)):
    term = normalise(body.term)
    if len(term) < 2:
        raise HTTPException(400, "Type a word or phrase.")
    lang = body.language if body.language in ("en", "ur") else "en"
    with db.engine().begin() as c:
        if c.execute(select(db.blocked_term.c.id).where(db.blocked_term.c.term == term)).first():
            raise HTTPException(409, "That term is already on the list.")
        c.execute(insert(db.blocked_term).values(term=term, language=lang, is_active=True, added_by=admin["id"],
                                                 created_at=db.now()))
    clear_cache()
    db.audit("blocked_term_added", lang, admin["id"], "blocked_term", term[:60])
    return {"ok": True}


@router.put("/console/blocked-terms/{tid}")
async def toggle_term(tid: int, body: ActiveIn, admin=Depends(require_admin)):
    with db.engine().begin() as c:
        n = c.execute(update(db.blocked_term).where(db.blocked_term.c.id == tid).values(is_active=body.active)).rowcount
    if not n:
        raise HTTPException(404, "Not found.")
    clear_cache()
    db.audit("blocked_term_changed", "on" if body.active else "off", admin["id"], "blocked_term", str(tid))
    return {"ok": True}


@router.delete("/console/blocked-terms/{tid}")
async def remove_term(tid: int, admin=Depends(require_admin)):
    with db.engine().begin() as c:
        n = c.execute(delete(db.blocked_term).where(db.blocked_term.c.id == tid)).rowcount
    if not n:
        raise HTTPException(404, "Not found.")
    clear_cache()
    db.audit("blocked_term_removed", "", admin["id"], "blocked_term", str(tid))
    return {"ok": True}


# ------------------------------------------------------------------ console: audit log and usage (read only)
@router.get("/console/audit")
async def console_audit(action: str = "", limit: int = 200, _admin=Depends(require_admin)):
    with db.engine().connect() as c:
        stmt = select(db.audit_log)
        if action:
            stmt = stmt.where(db.audit_log.c.action == action)
        rows = c.execute(stmt.order_by(db.audit_log.c.id.desc()).limit(min(max(limit, 1), 1000))).all()
        actions = [r.action for r in c.execute(select(db.audit_log.c.action).distinct())]
    return {"actions": sorted(a for a in actions if a),
            "rows": [{"id": r.id, "at": r.at, "actor": (r.user_id or "")[:8], "action": r.action,
                      "target": f"{r.target_type or ''} {(r.target_id or '')[:12]}".strip(),
                      "workspace": (r.workspace_id or "")[:8], "detail": r.detail} for r in rows]}


@router.get("/console/usage")
async def console_usage(limit: int = 200, _admin=Depends(require_admin)):
    with db.engine().connect() as c:
        rows = c.execute(select(db.usage_event).order_by(db.usage_event.c.id.desc()).limit(min(max(limit, 1), 1000))).all()
    return [{**dict(r._mapping), "workspace_id": (r.workspace_id or "")[:8]} for r in rows]
