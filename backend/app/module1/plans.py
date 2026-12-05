"""Plans and usage limits (Module 1, step 8).

Prices are display only: no payment is taken. The limits live in the `plans` table, so the super admin
can change them on the console without touching code. Counting is by calendar month, so no reset job
is needed: on the 1st of the month the count simply starts from zero.
"""
from __future__ import annotations

import datetime as dt

from fastapi import HTTPException
from sqlalchemy import func, select

from ..store import db

DEFAULT_PLANS = [
    {"key": "free", "name": "Free", "price_pkr": 0, "max_members": 1, "max_questions_per_month": 30,
     "max_uploads": 3, "max_upload_mb": 5, "sort": 1, "note": "For trying StartupGauge alone."},
    {"key": "founder", "name": "Founder", "price_pkr": 1500, "max_members": 2, "max_questions_per_month": 200,
     "max_uploads": 20, "max_upload_mb": 10, "sort": 2, "note": "For a founder and a co-founder."},
    # Team and Incubator prices were not in the material we had; placeholders, edit them on the console
    {"key": "team", "name": "Team", "price_pkr": 4000, "max_members": 5, "max_questions_per_month": 600,
     "max_uploads": 50, "max_upload_mb": 20, "sort": 3, "note": "For a small startup team."},
    {"key": "incubator", "name": "Incubator", "price_pkr": 12000, "max_members": 5, "max_questions_per_month": 1500,
     "max_uploads": 100, "max_upload_mb": 20, "sort": 4, "note": "For incubators: 5 members per startup workspace."},
]
KINDS = ("question", "member", "upload")


def all_plans() -> list[dict]:
    with db.engine().connect() as c:
        return [dict(r._mapping) for r in c.execute(select(db.plans).order_by(db.plans.c.sort))]


def plan_of(workspace: dict) -> dict:
    with db.engine().connect() as c:
        r = c.execute(select(db.plans).where(db.plans.c.key == (workspace.get("plan") or "free"))).first()
    return dict(r._mapping) if r else dict(DEFAULT_PLANS[0])


def month_start(today: dt.date | None = None) -> str:
    d = today or dt.date.today()
    return d.replace(day=1).isoformat()


def next_month(today: dt.date | None = None) -> dt.date:
    d = (today or dt.date.today()).replace(day=1)
    return (d.replace(year=d.year + 1, month=1) if d.month == 12 else d.replace(month=d.month + 1))


def counts(workspace_id: str) -> dict:
    """What a workspace has used: questions this month, members (plus open invites), stored files."""
    with db.engine().connect() as c:
        q = c.execute(select(func.count()).select_from(db.usage_event).where(
            db.usage_event.c.workspace_id == workspace_id, db.usage_event.c.event_type == "question",
            db.usage_event.c.created_at >= month_start())).scalar()
        m = c.execute(select(func.count()).select_from(db.memberships)
                      .where(db.memberships.c.workspace_id == workspace_id)).scalar()
        inv = c.execute(select(func.count()).select_from(db.invitations).where(
            db.invitations.c.workspace_id == workspace_id, db.invitations.c.accepted_at.is_(None),
            db.invitations.c.revoked.is_not(True), db.invitations.c.expires_at > db.now())).scalar()
        f = c.execute(select(func.count()).select_from(db.uploaded_file)
                      .where(db.uploaded_file.c.workspace_id == workspace_id)).scalar()
    return {"questions": q, "members": m, "open_invites": inv, "uploads": f}


def check_limit(workspace: dict, kind: str) -> dict:
    """One limit checker for every feature. Returns {allowed, used, limit, message}."""
    if kind not in KINDS:
        raise ValueError(kind)
    plan = plan_of(workspace)
    n = counts(workspace["id"])
    if kind == "question":
        used, limit = n["questions"], plan["max_questions_per_month"]
        when = next_month().strftime("%d %B %Y").lstrip("0")
        msg = (f"You have used all {limit} questions this month on the {plan['name']} plan. "
               f"Upgrade or wait until {when}.")
    elif kind == "member":
        used, limit = n["members"] + n["open_invites"], plan["max_members"]
        msg = (f"The {plan['name']} plan allows {limit} member{'s' if limit != 1 else ''} "
               f"(you have {n['members']} and {n['open_invites']} open invite{'s' if n['open_invites'] != 1 else ''}). "
               "Upgrade the plan or remove someone first.")
    else:
        used, limit = n["uploads"], plan["max_uploads"]
        msg = f"The {plan['name']} plan allows {limit} uploaded files. Delete a file or upgrade the plan."
    allowed = used < limit
    return {"allowed": allowed, "used": used, "limit": limit, "message": "" if allowed else msg, "plan": plan["name"]}


def enforce(workspace: dict, kind: str) -> dict:
    res = check_limit(workspace, kind)
    if not res["allowed"]:
        raise HTTPException(402, res["message"])
    return res
