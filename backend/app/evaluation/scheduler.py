"""Weekly automatic evaluation.

While the server runs, APScheduler fires `eval_schedule_cron` (default: Sundays 02:00): the full test, answers included.
A laptop is not always on at 02:00, so at start-up the server also checks: if the last automatic run is older than 7 days,
it checks the search in the background ("catch-up"). That check never calls an AI model: someone who has just opened the
app is about to use it, and 60 test questions would use up the free limit of the key.
For machines where the server is not running, scripts/schedule_weekly_eval.bat registers
the same job with Windows Task Scheduler.
"""
from __future__ import annotations

import asyncio
import datetime as dt

from sqlalchemy import select

from ..store import db
from . import dataset, runner

_scheduler = None


async def weekly_job(trigger: str = "weekly"):
    try:
        search_only = trigger == "catch-up"
        if not search_only:
            made = await dataset.synthesize_for_least_covered()
            print(f"[weekly eval] {made} new test-question candidates generated")
        rep = await runner.run_eval(trigger=trigger, retrieval_only=search_only, delay=4.0, log=lambda *_: None)
        print("[weekly eval] done:", rep["metrics"].get("retriever"))
    except Exception as e:  # noqa: BLE001
        print("[weekly eval] failed:", e)


def last_auto_run() -> dt.datetime | None:
    with db.engine().connect() as c:
        r = c.execute(select(db.eval_runs.c.created_at).where(db.eval_runs.c.trigger.in_(["weekly", "catch-up"]))
                      .order_by(db.eval_runs.c.created_at.desc())).first()
    return dt.datetime.fromisoformat(r.created_at) if r else None


def start(cron: str) -> dict:
    global _scheduler
    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    from apscheduler.triggers.cron import CronTrigger
    _scheduler = AsyncIOScheduler()
    _scheduler.add_job(weekly_job, CronTrigger.from_crontab(cron), id="weekly_eval", replace_existing=True,
                       misfire_grace_time=6 * 3600, coalesce=True)
    _scheduler.start()
    last = last_auto_run()
    catch_up = last is None or (dt.datetime.now() - last).days >= 7
    if catch_up and runner.load_gold():
        asyncio.get_event_loop().call_later(120, lambda: asyncio.ensure_future(weekly_job("catch-up")))
    job = _scheduler.get_job("weekly_eval")
    return {"next_run": str(job.next_run_time) if job else None, "catch_up_scheduled": catch_up}


def next_run() -> str | None:
    if not _scheduler:
        return None
    job = _scheduler.get_job("weekly_eval")
    return str(job.next_run_time) if job else None
