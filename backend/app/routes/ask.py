"""Asking: one question in, one checked answer out (or its progress as a stream), and the thumbs up or down."""
from __future__ import annotations

import asyncio
import json
from collections import OrderedDict

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from .. import chat, security as sec
from ..agents import orchestrator, research
from ..auth import require_user
from ..background import run_later
from ..config import settings
from ..evaluation import dataset, runner
from ..module1 import plans, workspaces
from ..module1.moderation import require_clean
from ..profile import routes as profile_routes
from ..profile import service as profile_service
from ..retrieval.index import INDEX
from ..store import db

router = APIRouter()
RESULTS: "OrderedDict[str, tuple]" = OrderedDict()     # recent results, for clients that lost the connection


def remember(res: dict, user: dict | None):
    RESULTS[res["request_id"]] = ((user or {}).get("id"), res)
    while len(RESULTS) > 200:
        RESULTS.popitem(last=False)


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    conversation_id: str | None = None
    use_profile: bool = True
    mode: str = Field(default="auto", pattern="^(auto|offline|research|research_offline)$")   # research = deep research agent
    request_id: str | None = Field(default=None, pattern="^[A-Za-z0-9-]{8,64}$")


class FeedbackIn(BaseModel):
    log_id: int
    value: int                            # 1 or -1
    note: str | None = Field(default=None, max_length=500)


async def _context(body: AskIn, user: dict | None) -> dict:
    """Everything the agents need besides the question: profile, memory, preferences."""
    ctx = {"profile": None, "profile_agents": None, "search_extra": None, "history": None, "summary": None,
           "prefs": {}, "conversation_id": body.conversation_id, "workspace": None}
    if not user:
        return ctx
    ctx["prefs"] = user.get("settings") or {}
    ws = workspaces.need_member(user)          # Module 1: questions run inside the current workspace
    ctx["workspace"] = ws
    require_clean(body.question, "chat_question", user["id"], ws["id"])     # never saved or sent to the AI
    plans.enforce(ws, "question")
    if body.use_profile:
        p, d = profile_routes.load(ws["id"])
        if p:
            ctx["profile"] = profile_service.for_prompt(p, d)
            ctx["profile_agents"] = d.get("agents")
            ctx["search_extra"] = profile_service.search_terms(p)
    if body.conversation_id:
        ctx["history"], ctx["summary"] = chat.memory(body.conversation_id, user["id"], ws["id"])
    else:
        ctx["conversation_id"] = chat.start(user["id"], body.question, ws["id"])
    return ctx


async def _run(body: AskIn, user: dict | None, ctx: dict, on_event=None) -> dict:
    runner.someone_is_asking()
    if body.mode.startswith("research"):           # deep research agent: a plan, several answers, one cited report
        res = await research.research(
            body.question, profile=ctx["profile"], mode="offline" if body.mode.endswith("offline") else "auto",
            user_id=(user or {}).get("id"), request_id=body.request_id, on_event=on_event, prefs=ctx["prefs"],
            profile_agents=ctx["profile_agents"], search_extra=ctx["search_extra"],
            workspace_id=(ctx.get("workspace") or {}).get("id"))
    else:
        res = await orchestrator.answer(
            body.question, ctx["profile"], ctx["history"], body.mode, user_id=(user or {}).get("id"),
            request_id=body.request_id, on_event=on_event, summary=ctx["summary"], prefs=ctx["prefs"],
            profile_agents=ctx["profile_agents"], search_extra=ctx["search_extra"],
            workspace_id=(ctx.get("workspace") or {}).get("id"))
    res["conversation_id"] = ctx["conversation_id"]
    res["personalised"] = bool(ctx["profile"])
    if ctx.get("workspace"):
        tokens = (len(body.question) + len(res.get("answer") or "")) // 4 if res.get("provider") not in (None, "offline") else 0
        db.usage("question", ctx["workspace"]["id"], tokens=tokens,
                 cost_pkr=round(tokens / 1000 * settings.cost_pkr_per_1k_tokens, 4),
                 seconds=round((res.get("timings", {}) or {}).get("total_ms", 0) / 1000, 2) or None)
    if user and ctx["conversation_id"]:
        chat.save_turn(ctx["conversation_id"], body.question, res["answer"], res["request_id"])
        run_later(chat.refresh_summary(ctx["conversation_id"]), "chat summary")
    remember(res, user)
    return res


def _own_id(body: AskIn) -> None:
    """The browser picks the request id, so it can fetch the answer after a lost connection. One that is already taken is
    dropped: an id must never lead to somebody else's answer."""
    if not body.request_id:
        return
    with db.engine().connect() as c:
        taken = body.request_id in RESULTS or c.execute(select(db.query_log.c.id).where(db.query_log.c.request_id == body.request_id)).first()
    if taken:
        body.request_id = None


def _ready():
    if not INDEX.rows:
        raise HTTPException(503, "The knowledge base is empty. Rebuild it from the Knowledge base page.")


@router.post("/api/ask")
async def ask(body: AskIn, request: Request, user: dict | None = Depends(require_user)):
    _ready()
    sec.limit_questions(request, user)
    _own_id(body)
    return await _run(body, user, await _context(body, user))


@router.post("/api/ask/stream")
async def ask_stream(body: AskIn, request: Request, user: dict | None = Depends(require_user)):
    """Server-Sent Events: progress of each stage, then the final result.
    If the connection drops, the server keeps working and saves the answer under its request id;
    the browser fetches GET /api/ask/{request_id} instead of asking again."""
    _ready()
    sec.limit_questions(request, user)
    _own_id(body)
    ctx = await _context(body, user)
    q: asyncio.Queue = asyncio.Queue()

    async def work():
        try:
            res = await _run(body, user, ctx, on_event=q.put_nowait)
            await q.put({"type": "result", "result": res})
        except Exception as e:  # noqa: BLE001
            await q.put({"type": "error", "error": f"Something went wrong while answering ({type(e).__name__})."})
        await q.put(None)

    task = run_later(work(), "answer")     # keeps running even if the browser disconnects
    await q.put({"type": "conversation", "conversation_id": ctx["conversation_id"]})

    async def gen():
        while True:
            item = await q.get()
            if item is None:
                break
            yield f"data: {json.dumps(item, default=str)}\n\n"
        await task

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/api/ask/{request_id}")
async def get_result(request_id: str, user: dict | None = Depends(require_user)):
    uid = (user or {}).get("id")
    if request_id in RESULTS and RESULTS[request_id][0] == uid:
        return RESULTS[request_id][1]
    with db.engine().connect() as c:
        r = c.execute(select(db.query_log.c.trace, db.query_log.c.user_id)
                      .where(db.query_log.c.request_id == request_id)).first()
    if not r or r.user_id != uid:
        raise HTTPException(404, "Not ready yet or unknown request.")
    return r.trace


@router.post("/api/feedback")
async def feedback(body: FeedbackIn, user: dict | None = Depends(require_user)):
    if body.value not in (1, -1):
        raise HTTPException(400, "Feedback must be 1 or -1.")
    with db.engine().begin() as c:
        r = c.execute(select(db.query_log).where(db.query_log.c.id == body.log_id)).first()
        if not r or r.user_id != (user or {}).get("id"):
            raise HTTPException(404, "Unknown answer.")
        c.execute(update(db.query_log).where(db.query_log.c.id == body.log_id)
                  .values(feedback=body.value, feedback_note=body.note))
    trace = r.trace or {}
    if r.workspace_id and any(s.get("domain") == "org" for s in trace.get("sources", [])):
        # an answer from an organization's own files stays private: it never enters the shared test set
        return {"ok": True, "candidate_id": None}
    docs = sorted({s["doc_id"] for s in trace.get("sources", []) if s.get("used")})
    cid = dataset.add_candidate("feedback" if body.value > 0 else "feedback-negative", r.question,
                                r.answer if body.value > 0 else "", docs, [], body.log_id)
    return {"ok": True, "candidate_id": cid}
