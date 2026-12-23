"""Question quality: which questions go wrong, what kind of problem, where, and whether a fix worked.

Sir's flow: the super admin watches every organization's problem questions, fixes the cause once at the top
(the shared knowledge base, the router, the test set), re-checks the questions with the updated system, and
the fix reaches every organization at the same time. Organization admins see the same page for their own
team only, and cannot change anything shared.

  GET  /api/quality                    summary + problem list (super admin: all organizations; org admin: own)
  PUT  /api/quality/{log_id}           status open | fixed | ignored, with a note
  POST /api/quality/{log_id}/recheck   runs the question again with the current system (nothing is logged)
  POST /api/quality/recheck            re-checks every open problem in the background
  POST /api/quality/{log_id}/teach     super admin: add the question to the router as "should answer" or
                                       "should decline"; applies to every organization at once
  POST /api/quality/{log_id}/test-set  super admin: propose the question for the evaluation test set
  GET  /api/quality/examples           super admin: the router examples added so far (DELETE to remove one)
  GET  /api/quality/csv                the filtered list as CSV

Privacy: no names or emails are returned, only the organization, the question and what went wrong.
"""
from __future__ import annotations

import asyncio
import csv
import datetime as dt
import io
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, insert, select, update

from .agents.registry import AGENTS, ORG_AGENT
from .auth import current_user, require_admin
from .background import run_later
from .config import settings
from .module1.workspaces import need_admin
from .security import plain_cell
from .store import db

router = APIRouter(prefix="/api", tags=["quality"])

KINDS = {
    "not_found": "Not in the documents",
    "low_confidence": "Low confidence",
    "negative_feedback": "Thumbs down",
    "declined": "Declined as off-topic or live data",
    "blocked": "Blocked as unlawful or rule-breaking",
    "no_ai": "No AI model answered",
    "slow": "Slow answer",
}
STATUSES = ("open", "fixed", "ignored")
_LABEL_ROUTE = {"Greeting": "greeting", "Out of scope": "out_of_scope", "Live data": "live_data",
                "Not allowed": "unsafe", "Blocked": "blocked"}
TEACH = {"in_scope": "Should be answered", "out_of_scope": "Should be declined as off-topic",
         "live_data": "Should be declined as live data", "unsafe": "Should be refused as unlawful"}
RECHECK: dict[str, dict] = {}            # scope -> progress of "re-check all open"


def route_of(r) -> str:
    return getattr(r, "route", None) or _LABEL_ROUTE.get(r.confidence_label or "", "in_scope")


def kinds_of(r) -> list[str]:
    """What went wrong with one logged answer (empty list = no problem)."""
    route, k = route_of(r), []
    if r.feedback == -1:
        k.append("negative_feedback")
    if route in ("out_of_scope", "live_data"):
        k.append("declined")
    elif route in ("unsafe", "blocked"):
        k.append("blocked")
    elif route == "in_scope":
        if r.abstained:
            k.append("not_found")
        elif r.confidence_label == "Low" or (r.confidence is not None and r.confidence < settings.quality_low_confidence):
            k.append("low_confidence")
        if r.degraded:
            k.append("no_ai")
    if (r.latency_ms or 0) > settings.quality_slow_ms and r.cached_from is None:
        k.append("slow")
    return k


def _agent_name(key: str) -> str:
    return ORG_AGENT.name if key == ORG_AGENT.key else (AGENTS[key].name if key in AGENTS else key)


# ------------------------------------------------------------------ scope: who sees what
def _scope(user: dict | None, workspace_id: str | None) -> tuple[str | None, bool]:
    """(workspace filter, is super admin). Org admins are always limited to their current workspace."""
    if user and user.get("role") == "admin":
        return (workspace_id or None), True
    ws = need_admin(user)                 # 401 / 403 for members and strangers
    return ws["id"], False


def _rows(ws_filter: str | None, days: int):
    since = (dt.datetime.now() - dt.timedelta(days=max(1, min(days, 365)))).isoformat(timespec="seconds")
    q = db.query_log.c
    stmt = (select(q.id, q.created_at, q.question, q.language, q.confidence, q.confidence_label, q.abstained,
                   q.degraded, q.feedback, q.feedback_note, q.latency_ms, q.agents, q.route, q.workspace_id,
                   q.cached_from, q.provider, q.user_id)
            .where(q.created_at >= since, q.user_id.is_not(None)))
    if ws_filter:
        stmt = stmt.where(q.workspace_id == ws_filter)
    with db.engine().connect() as c:
        rows = c.execute(stmt.order_by(q.id.desc()).limit(5000)).all()
        ids = [r.id for r in rows]
        issues = {}
        for i in range(0, len(ids), 500):
            for x in c.execute(select(db.query_issue).where(db.query_issue.c.log_id.in_(ids[i:i + 500]))):
                issues[x.log_id] = dict(x._mapping)
        names = {r.id: r.name for r in c.execute(select(db.workspaces.c.id, db.workspaces.c.name))}
    return rows, issues, names


def _item(r, kinds, issue, names) -> dict:
    return {"log_id": r.id, "created_at": r.created_at, "question": r.question, "language": r.language,
            "kinds": kinds, "label": r.confidence_label, "confidence": r.confidence,
            "agents": [_agent_name(a) for a in (r.agents or [])], "route": route_of(r),
            "workspace_id": r.workspace_id,
            "workspace": (names.get(r.workspace_id) or "Deleted organization") if r.workspace_id else None,
            "feedback_note": r.feedback_note, "latency_ms": r.latency_ms,
            "status": (issue or {}).get("status") or "open", "note": (issue or {}).get("note"),
            "recheck": (issue or {}).get("recheck")}


def build(ws_filter: str | None, is_super: bool, days: int = 30, kind: str = "", status: str = "open",
          text: str = "") -> dict:
    rows, issues, names = _rows(ws_filter, days)
    by_kind, by_ws, by_agent, by_lang, per_day = Counter(), {}, Counter(), Counter(), Counter()
    items, problems, open_n = [], 0, 0
    for r in rows:
        ks = kinds_of(r)
        wkey = r.workspace_id or ""
        w = by_ws.setdefault(wkey, {"workspace_id": r.workspace_id if r.workspace_id in names else None,
                                    "name": names.get(r.workspace_id) or ("Deleted organization" if r.workspace_id else "No workspace"),
                                    "questions": 0, "problems": 0, "open": 0})
        w["questions"] += 1
        if not ks:
            continue
        problems += 1
        st = (issues.get(r.id) or {}).get("status") or "open"
        open_n += st == "open"
        w["problems"] += 1
        w["open"] += st == "open"
        by_kind.update(ks)
        for a in (r.agents or ["none"]):
            by_agent[_agent_name(a) if a != "none" else "No agent (not searched)"] += 1
        by_lang[r.language or "en"] += 1
        per_day[r.created_at[:10]] += 1
        if kind and kind not in ks:
            continue
        if status != "all" and st != status:
            continue
        if text and text.lower() not in (r.question or "").lower():
            continue
        if len(items) < 300:
            items.append(_item(r, ks, issues.get(r.id), names))
    span = max(1, min(days, 90))
    day_list = [(dt.date.today() - dt.timedelta(days=i)).isoformat() for i in range(span - 1, -1, -1)]
    for w in by_ws.values():
        w["rate"] = round(w["problems"] / w["questions"], 3) if w["questions"] else 0.0
    return {
        "scope": "all organizations" if is_super and not ws_filter else (names.get(ws_filter) if ws_filter else ""),
        "is_super": is_super, "days": days,
        "totals": {"questions": len(rows), "problems": problems, "open": open_n,
                   "rate": round(problems / len(rows), 3) if rows else 0.0},
        "by_kind": [{"kind": k, "label": KINDS[k], "count": by_kind.get(k, 0)} for k in KINDS],
        "by_workspace": sorted(by_ws.values(), key=lambda w: (-w["problems"], w["name"].lower())) if is_super else [],
        "by_agent": [{"agent": a, "count": n} for a, n in by_agent.most_common()],
        "by_language": [{"language": {"en": "English", "ur": "Urdu"}.get(k, k), "count": n} for k, n in by_lang.most_common()],
        "per_day": [{"day": d, "problems": per_day.get(d, 0)} for d in day_list],
        "items": items, "kinds": KINDS, "teach": TEACH if is_super else {},
    }


@router.get("/quality")
async def quality(days: int = 30, kind: str = "", status: str = "open", workspace_id: str | None = None,
                  q: str = "", user: dict | None = Depends(current_user)):
    ws_filter, is_super = _scope(user, workspace_id)
    if kind and kind not in KINDS:
        raise HTTPException(400, "Unknown problem type.")
    if status not in STATUSES + ("all",):
        raise HTTPException(400, "Unknown status.")
    return await asyncio.to_thread(build, ws_filter, is_super, days, kind, status, q.strip()[:100])


@router.get("/quality/csv")
async def quality_csv(days: int = 30, kind: str = "", status: str = "all", workspace_id: str | None = None,
                      user: dict | None = Depends(current_user)):
    ws_filter, is_super = _scope(user, workspace_id)
    data = await asyncio.to_thread(build, ws_filter, is_super, days, kind if kind in KINDS else "", status
                                   if status in STATUSES + ("all",) else "all")
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["date", "organization", "question", "language", "problems", "answer label", "confidence", "agents",
                "status", "note", "recheck label"])
    for i in data["items"]:
        w.writerow([plain_cell(v) for v in (
            i["created_at"], i["workspace"] or "", i["question"], i["language"], "; ".join(KINDS[k] for k in i["kinds"]), i["label"],
            i["confidence"], "; ".join(i["agents"]), i["status"], i["note"] or "", (i["recheck"] or {}).get("label", ""))])
    return Response("﻿" + buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="startupgauge_question_quality.csv"'})


# ------------------------------------------------------------------ actions on one problem question
def _load_log(log_id: int, user: dict | None):
    with db.engine().connect() as c:
        r = c.execute(select(db.query_log).where(db.query_log.c.id == log_id)).first()
    if not r:
        raise HTTPException(404, "Not found.")
    ws_filter, is_super = _scope(user, None)
    if not is_super and r.workspace_id != ws_filter:
        raise HTTPException(404, "Not found.")        # another organization's question: it does not exist for you
    return r, is_super


def _upsert(log_id: int, user_id: str, **values) -> None:
    with db.engine().begin() as c:
        have = c.execute(select(db.query_issue.c.log_id).where(db.query_issue.c.log_id == log_id)).first()
        values.update(updated_by=user_id, updated_at=db.now())
        if have:
            c.execute(update(db.query_issue).where(db.query_issue.c.log_id == log_id).values(**values))
        else:
            c.execute(insert(db.query_issue).values(log_id=log_id, **{"status": "open", **values}))


class IssueIn(BaseModel):
    status: str = Field(pattern="^(open|fixed|ignored)$")
    note: str | None = Field(default=None, max_length=500)


@router.put("/quality/{log_id}")
async def set_status(log_id: int, body: IssueIn, user: dict | None = Depends(current_user)):
    r, _ = _load_log(log_id, user)
    _upsert(log_id, user["id"], status=body.status, **({"note": body.note.strip()} if body.note is not None else {}))
    db.audit("quality_status", body.status, user["id"], "question", str(log_id), r.workspace_id)
    return {"ok": True, "status": body.status}


async def _recheck_one(r) -> dict:
    """The same question through the CURRENT system (documents, router, models), inside the same
    organization; nothing is logged or cached, so the check never changes the statistics."""
    from .agents import orchestrator
    res = await orchestrator.answer(r.question, mode="auto", use_cache=False, log=False, workspace_id=r.workspace_id)

    class _Row:                                  # what kinds_of() needs, from the new result
        feedback, cached_from = None, None
        route = res.get("route") or "in_scope"
        abstained, degraded = res["not_found"], res["degraded"]
        confidence, confidence_label = res["confidence"], res["confidence_label"]
        latency_ms = (res.get("timings") or {}).get("total_ms")
    now_kinds = [k for k in kinds_of(_Row) if k != "slow"]
    return {"at": db.now(), "route": _Row.route, "label": res["confidence_label"], "confidence": res["confidence"],
            "not_found": res["not_found"], "agents": [a["name"] for a in res["agents"]],
            "answer": (res.get("answer") or "")[:500], "kinds": now_kinds, "solved": not now_kinds}


@router.post("/quality/{log_id}/recheck")
async def recheck(log_id: int, user: dict | None = Depends(current_user)):
    r, _ = _load_log(log_id, user)
    out = await _recheck_one(r)
    _upsert(log_id, user["id"], recheck=out)
    return out


class RecheckAllIn(BaseModel):
    workspace_id: str | None = None


@router.post("/quality/recheck")
async def recheck_open(body: RecheckAllIn, user: dict | None = Depends(current_user)):
    ws_filter, is_super = _scope(user, body.workspace_id)
    key = ws_filter or "all"
    if RECHECK.get(key, {}).get("running"):
        raise HTTPException(409, "A re-check is already running.")
    data = await asyncio.to_thread(build, ws_filter, is_super, 90, "", "open")
    ids = [i["log_id"] for i in data["items"]][:100]
    RECHECK[key] = {"running": True, "total": len(ids), "done": 0, "solved": 0, "started_at": db.now()}

    async def work():
        for log_id in ids:
            try:
                with db.engine().connect() as c:
                    r = c.execute(select(db.query_log).where(db.query_log.c.id == log_id)).first()
                out = await _recheck_one(r)
                _upsert(log_id, user["id"], recheck=out)
                RECHECK[key]["solved"] += out["solved"]
            except Exception as e:  # noqa: BLE001
                print("recheck error:", e)
            RECHECK[key]["done"] += 1
        RECHECK[key].update(running=False, finished_at=db.now())
    run_later(work(), "re-check")
    db.audit("quality_recheck_all", f"{len(ids)} questions", user["id"], "system", None, ws_filter)
    return RECHECK[key]


@router.get("/quality/recheck")
async def recheck_status(workspace_id: str | None = None, user: dict | None = Depends(current_user)):
    ws_filter, _ = _scope(user, workspace_id)
    return RECHECK.get(ws_filter or "all", {"running": False, "total": 0, "done": 0, "solved": 0})


class TeachIn(BaseModel):
    route: str = Field(pattern="^(in_scope|out_of_scope|live_data|unsafe)$")


@router.post("/quality/{log_id}/teach")
async def teach(log_id: int, body: TeachIn, admin=Depends(require_admin)):
    """Super admin only: the router change applies to every organization at once."""
    from .agents.query_router import reload_learned
    r, _ = _load_log(log_id, admin)
    text = (r.question or "").strip()[:500]
    if not text:
        raise HTTPException(400, "This question has no text.")
    with db.engine().begin() as c:
        same = c.execute(select(db.route_example.c.id).where(db.route_example.c.text == text,
                                                             db.route_example.c.route == body.route)).first()
        if not same:
            c.execute(delete(db.route_example).where(db.route_example.c.text == text))   # one route per question
            c.execute(insert(db.route_example).values(route=body.route, text=text, source_log_id=log_id,
                                                      added_by=admin["id"], created_at=db.now(), active=True))
    reload_learned()
    _upsert(log_id, admin["id"], note=f"Router taught: {TEACH[body.route]}")
    db.audit("router_example_added", body.route, admin["id"], "question", str(log_id), r.workspace_id)
    return {"ok": True, "route": body.route}


@router.post("/quality/{log_id}/test-set")
async def to_test_set(log_id: int, admin=Depends(require_admin)):
    from .evaluation import dataset
    r, _ = _load_log(log_id, admin)
    docs = sorted({s["doc_id"] for s in ((r.trace or {}).get("sources") or [])
                   if s.get("used") and not str(s["doc_id"]).startswith("org-")})   # organization files stay private
    cid = dataset.add_candidate("quality", r.question, "", docs, [], log_id)
    _upsert(log_id, admin["id"], note="Proposed for the test set")
    return {"candidate_id": cid}


@router.get("/quality/examples")
async def examples(_admin=Depends(require_admin)):
    from .agents.query_router import learned_examples
    return [{"id": e["id"], "route": e["route"], "label": TEACH.get(e["route"], e["route"]), "text": e["text"],
             "created_at": e["created_at"]} for e in learned_examples()]


@router.delete("/quality/examples/{eid}")
async def remove_example(eid: int, admin=Depends(require_admin)):
    from .agents.query_router import reload_learned
    with db.engine().begin() as c:
        n = c.execute(delete(db.route_example).where(db.route_example.c.id == eid)).rowcount
    if not n:
        raise HTTPException(404, "Not found.")
    reload_learned()
    db.audit("router_example_removed", str(eid), admin["id"], "system", str(eid), None)
    return {"ok": True}
