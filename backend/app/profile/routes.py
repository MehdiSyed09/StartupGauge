"""Onboarding, startup profile, checklist and recommended questions.

Module 1: the profile belongs to the workspace (one startup), not to one person, so every member sees and
edits the same profile. The profile and checklist rows are keyed by the workspace ID.
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, insert, select

from ..auth import current_user
from ..module1.moderation import require_clean
from ..module1.workspaces import need_member
from ..retrieval.index import INDEX
from ..store import db
from . import questions as Q
from . import service, steps

router = APIRouter(prefix="/api", tags=["profile"])


def _need(user):
    if not user:
        raise HTTPException(401, "Please sign in.")
    return user


def load(user_id: str) -> tuple[dict | None, dict | None]:
    with db.engine().connect() as c:
        r = c.execute(select(db.profiles).where(db.profiles.c.user_id == user_id)).first()
    if not r or not r.completed:
        return None, None
    return r.profile, r.derived


@router.get("/onboarding/questions")
async def onboarding_questions():
    return {"questions": Q.QUESTIONS}


@router.get("/onboarding/steps")
async def onboarding_steps():
    return {"steps": steps.steps_for_client()}


@router.get("/profile")
async def get_profile(user: dict | None = Depends(current_user)):
    ws = need_member(user)
    p, d = load(ws["id"])
    extra = {"steps": steps.state(ws["id"]), "can_edit": ws["my_role"] != "super", "workspace": ws["name"]}
    if not p:
        return {"completed": False, "answers": {}, "derived": None, "recommended": [], **extra}
    return {"completed": True, "answers": p, "derived": d, "recommended": service.recommended_questions(p, d),
            "labels": {k: Q.label(k if k != "city" else "", v) for k, v in p.items() if isinstance(v, str)}, **extra}


@router.put("/profile/step/{n}")
async def save_step(n: int, answers: dict, user: dict | None = Depends(current_user)):
    """Saves one step of the 4-step form (5 = investors, optional). Resume works from completed_steps."""
    ws = need_member(user, write=True)
    st = await asyncio.to_thread(steps.save_step, ws["id"], n, answers, user["id"])
    p, d = load(ws["id"])
    return {"steps": st, "completed": bool(p), "derived": d,
            "recommended": service.recommended_questions(p, d) if p else []}


@router.get("/profile/text")
async def profile_text(user: dict | None = Depends(current_user)):
    ws = need_member(user)
    return {"text": steps.profile_as_text(ws["id"])}


@router.put("/profile")
async def save_profile(answers: dict, user: dict | None = Depends(current_user)):
    """Validate the answers, compare them with the database, and store the derived profile."""
    u = _need(user)
    ws = need_member(u, write=True)
    p = service.validate(answers)
    for k in steps.FREE_TEXT:
        require_clean(p.get(k), f"profile_{k}", u["id"], ws["id"])
    steps.save_full(ws["id"], answers, u["id"])
    d = await asyncio.to_thread(service.derive, p)
    with db.engine().begin() as c:
        c.execute(delete(db.profiles).where(db.profiles.c.user_id == ws["id"]))
        c.execute(insert(db.profiles).values(user_id=ws["id"], profile=p, derived=d, completed=True, updated_at=db.now()))
    db.audit("profile_saved", d["segment"], u["id"], "profile", ws["id"], ws["id"])
    return {"completed": True, "answers": p, "derived": d, "recommended": service.recommended_questions(p, d)}


@router.get("/checklist")
async def get_checklist(user: dict | None = Depends(current_user)):
    ws = need_member(user)
    p, d = load(ws["id"])
    if not p:
        raise HTTPException(409, "Complete your startup profile first.")
    with db.engine().connect() as c:
        r = c.execute(select(db.checklists).where(db.checklists.c.user_id == ws["id"])).first()
    fresh = r and r.profile_hash == d["profile_hash"] and r.corpus_version == INDEX.version
    return {"ready": bool(fresh), "items": r.items if fresh else [], "created_at": r.created_at if fresh else None,
            "rules_total": len(d.get("rules", []))}


@router.post("/checklist")
async def make_checklist(user: dict | None = Depends(current_user)):
    """Checks every matched rule against the documents (takes 20 to 60 seconds on a laptop)."""
    ws = need_member(user)
    p, d = load(ws["id"])
    if not p:
        raise HTTPException(409, "Complete your startup profile first.")
    items = await asyncio.to_thread(service.build_checklist, p, d)
    with db.engine().begin() as c:
        c.execute(delete(db.checklists).where(db.checklists.c.user_id == ws["id"]))
        c.execute(insert(db.checklists).values(user_id=ws["id"], items=items, profile_hash=d["profile_hash"],
                                               corpus_version=INDEX.version, created_at=db.now()))
    return {"ready": True, "items": items, "created_at": db.now(), "rules_total": len(items)}
