"""StartupGauge API (FastAPI). Start it with Start_StartupGauge.bat, then open http://localhost:8000"""
from __future__ import annotations

import asyncio
import json
import time
from collections import OrderedDict
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update

from . import chat, orgkb, security as sec
from .agents import orchestrator, research
from .agents.registry import AGENTS, ORG_AGENT
from .auth import current_user, require_admin, require_user
from .auth import router as auth_router
from .chat import router as chat_router
from .config import ROOT, settings
from .evaluation import dataset, monitor, runner, scheduler
from .lab import router as lab_router
from .ingest import pipeline
from .llm.providers import CHAIN, load_keys, save_keys
from .module1 import console as m1_console
from .module1 import plans as m1_plans
from .module1 import uploads as m1_uploads
from .module1 import workspaces as m1_workspaces
from .module1.moderation import require_clean
from .profile import routes as profile_routes
from .profile import service as profile_service
from .quality import router as quality_router
from .retrieval import models
from .retrieval.index import INDEX
from .store import db

RESULTS: "OrderedDict[str, tuple]" = OrderedDict()     # recent results, for clients that lost the connection


def remember(res: dict, user: dict | None):
    RESULTS[res["request_id"]] = ((user or {}).get("id"), res)
    while len(RESULTS) > 200:
        RESULTS.popitem(last=False)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    INDEX.load()
    if INDEX.rows:
        await asyncio.to_thread(models.embedder)        # load models once, so the first question is fast
        await asyncio.to_thread(models.reranker)
        await asyncio.to_thread(orchestrator.MEMORY.load)
    n = orgkb.process_pending()                       # organization files saved but not yet indexed
    if n:
        print(f"Indexing {n} organization file(s) in the background")
    try:
        info = scheduler.start(settings.eval_schedule_cron)
        print("Weekly evaluation scheduled:", info)
    except Exception as e:  # noqa: BLE001
        print("Scheduler not started:", e)
    yield


app = FastAPI(title="StartupGauge RAG API", version="2.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins.split(","), allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    # Google sign-in on http://localhost needs this referrer policy (Google Identity Services docs)
    resp.headers["Referrer-Policy"] = "no-referrer-when-downgrade"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"
    return resp


app.include_router(auth_router)
app.include_router(profile_routes.router)
app.include_router(chat_router)
app.include_router(m1_workspaces.router)      # Module 1: workspaces, members, invites, plans
app.include_router(m1_uploads.router)         # Module 1: private uploads
app.include_router(m1_console.router)         # Module 1: super admin console and analytics
app.include_router(monitor.router)           # super admin: quality gate, live drift, knowledge gaps
app.include_router(lab_router)               # super admin: every retrieval step of one question, side by side
app.include_router(quality_router)            # problem questions: super admin (all) and organization admins (own)


# ------------------------------------------------------------------ request bodies
class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    conversation_id: str | None = None
    use_profile: bool = True
    mode: str = Field(default="auto", pattern="^(auto|offline|research|research_offline)$")   # research = deep research agent
    request_id: str | None = Field(default=None, max_length=64)


class FeedbackIn(BaseModel):
    log_id: int
    value: int                            # 1 or -1
    note: str | None = Field(default=None, max_length=500)


class IndexIn(BaseModel):
    kind: str = Field(pattern="^(faiss_flat|hnsw|ivf|flat)$")


class KeysIn(BaseModel):
    gemini: str | None = Field(default=None, max_length=200)
    groq: str | None = Field(default=None, max_length=200)


class EvalIn(BaseModel):
    limit: int | None = None
    retrieval_only: bool = False


class ApproveIn(BaseModel):
    question: str | None = None
    answer: str | None = None
    doc_ids: list[str] | None = None
    key_facts: list | None = None
    gold_pages: list[int] | None = None
    answerable: bool | None = None


# ------------------------------------------------------------------ ask
async def _context(body: AskIn, user: dict | None) -> dict:
    """Everything the agents need besides the question: profile, memory, preferences."""
    ctx = {"profile": None, "profile_agents": None, "search_extra": None, "history": None, "summary": None,
           "prefs": {}, "conversation_id": body.conversation_id, "workspace": None}
    if not user:
        return ctx
    ctx["prefs"] = user.get("settings") or {}
    ws = m1_workspaces.need_member(user)          # Module 1: questions run inside the current workspace
    ctx["workspace"] = ws
    require_clean(body.question, "chat_question", user["id"], ws["id"])     # never saved or sent to the AI
    m1_plans.enforce(ws, "question")
    if body.use_profile:
        p, d = profile_routes.load(ws["id"])
        if p:
            ctx["profile"] = profile_service.for_prompt(p, d)
            ctx["profile_agents"] = d.get("agents")
            ctx["search_extra"] = profile_service.search_terms(p)
    if body.conversation_id:
        ctx["history"], ctx["summary"] = chat.memory(body.conversation_id, user["id"])
    else:
        ctx["conversation_id"] = chat.start(user["id"], body.question)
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
        asyncio.create_task(chat.refresh_summary(ctx["conversation_id"]))
    remember(res, user)
    return res


def _ready():
    if not INDEX.rows:
        raise HTTPException(503, "The knowledge base is empty. Rebuild it from the Knowledge base page.")


@app.post("/api/ask")
async def ask(body: AskIn, request: Request, user: dict | None = Depends(require_user)):
    _ready()
    sec.limit_questions(request, user)
    return await _run(body, user, await _context(body, user))


@app.post("/api/ask/stream")
async def ask_stream(body: AskIn, request: Request, user: dict | None = Depends(require_user)):
    """Server-Sent Events: progress of each stage, then the final result.
    If the connection drops, the server keeps working and saves the answer under its request id;
    the browser fetches GET /api/ask/{request_id} instead of asking again."""
    _ready()
    sec.limit_questions(request, user)
    ctx = await _context(body, user)
    q: asyncio.Queue = asyncio.Queue()

    async def work():
        try:
            res = await _run(body, user, ctx, on_event=q.put_nowait)
            await q.put({"type": "result", "result": res})
        except Exception as e:  # noqa: BLE001
            await q.put({"type": "error", "error": f"Something went wrong while answering ({type(e).__name__})."})
        await q.put(None)

    task = asyncio.create_task(work())     # keeps running even if the browser disconnects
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


@app.get("/api/ask/{request_id}")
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


@app.post("/api/feedback")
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


# ------------------------------------------------------------------ info
@app.get("/api/health")
async def health():
    return {"status": "ok", "index": INDEX.stats(), "providers": CHAIN.health(),
            "next_weekly_eval": scheduler.next_run(), "eval_running": runner.status()}


@app.get("/api/agents")
async def agents(user: dict | None = Depends(current_user)):
    stats = INDEX.stats()["by_domain"]
    out = [{"key": a.key, "name": a.name, "covers": a.covers, "examples": list(a.examples),
            "passages": stats.get(a.key, 0),
            "documents": sum(1 for d in INDEX.documents if a.key in (d.get("domains") or [d["domain"]])
                             and d.get("status", "active") != "removed")}
           for a in AGENTS.values()]
    ws = m1_workspaces.current_workspace(user) if user else None
    if ws:                                        # the seventh agent: this organization's own files, if it has any
        with db.engine().connect() as c:
            files = c.execute(select(func.count(), func.coalesce(func.sum(db.uploaded_file.c.n_passages), 0))
                              .where(db.uploaded_file.c.workspace_id == ws["id"],
                                     db.uploaded_file.c.status == "ready")).first()
        if files and files[0]:
            out.insert(0, {"key": ORG_AGENT.key, "name": ORG_AGENT.name, "covers": ORG_AGENT.covers, "examples": [],
                           "passages": int(files[1] or 0), "documents": int(files[0])})
    return out


@app.get("/api/documents")
async def documents(user: dict | None = Depends(require_user)):
    """Everyone can see which documents answers come from; only admins can change them."""
    keep = ("doc_id", "title", "domain", "url", "pages", "n_chunks", "added_at", "version", "status", "flags")
    return sorted(({k: d.get(k) for k in keep} for d in INDEX.documents if d.get("status", "active") != "removed"),
                  key=lambda d: (d["domain"], d["title"]))


@app.get("/api/documents/{doc_id}/versions")
async def document_versions(doc_id: str, _admin=Depends(require_admin)):
    with db.engine().connect() as c:
        rs = c.execute(select(db.document_versions).where(db.document_versions.c.doc_id == doc_id)
                       .order_by(db.document_versions.c.version.desc())).all()
    return [dict(r._mapping) for r in rs]


def _check_upload(file: UploadFile, data: bytes) -> str:
    ext = Path(file.filename or "").suffix.lower()
    if ext not in (".pdf", ".txt"):
        raise HTTPException(400, "Only PDF or TXT files can be added.")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(400, f"The file is larger than {settings.max_upload_mb} MB.")
    if ext == ".pdf" and not data.startswith(b"%PDF"):
        raise HTTPException(400, "This file is not a real PDF.")
    return ext


@app.post("/api/documents")
async def upload(file: UploadFile = File(...), title: str = Form(..., max_length=200), domain: str = Form(...),
                 note: str = Form("", max_length=300), replace_id: str = Form("", max_length=120),
                 admin=Depends(require_admin)):
    """New file name = new document. Same name, or replace_id set = a new version of that document."""
    if domain not in AGENTS:
        raise HTTPException(400, f"Pick one of: {', '.join(AGENTS)}")
    data = await file.read()
    ext = _check_upload(file, data)
    try:
        info = await asyncio.to_thread(pipeline.add_or_replace, data, ext, sec.clean_text(title, "the title", 200, True),
                                       domain, admin["email"], note, replace_id or Path(file.filename or "document").stem)
    except ValueError as e:
        raise HTTPException(400, str(e))
    await asyncio.to_thread(orchestrator.MEMORY.load)       # corpus changed -> old cached answers retire
    db.audit("document_" + info["action"], f"{info['doc_id']} v{info['version']}", admin["id"])
    asyncio.create_task(dataset.synthesize_for_least_covered(n_docs=1, per_doc=3))
    return info


@app.delete("/api/documents/{doc_id}")
async def remove_document(doc_id: str, admin=Depends(require_admin)):
    info = await asyncio.to_thread(pipeline.remove_document, doc_id, admin["email"])
    await asyncio.to_thread(orchestrator.MEMORY.load)
    db.audit("document_removed", doc_id, admin["id"])
    return info


@app.get("/api/settings")
async def get_settings(_admin=Depends(require_admin)):
    keys = load_keys()
    return {"keys": {"gemini": sec.mask(keys.get("gemini")), "groq": sec.mask(keys.get("groq"))},
            "keys_encrypted": True, "vector_store": settings.vector_store, "vector_index": settings.vector_index,
            "embed_model": settings.embed_model, "rerank_model": settings.rerank_model,
            "gemini_models": settings.gemini_models, "groq_models": settings.groq_models,
            "ollama_models": settings.ollama_models, "params": settings.scaling_params(),
            "eval_schedule_cron": settings.eval_schedule_cron, "google_sign_in": bool(settings.google_client_id)}


@app.get("/api/settings/index")
async def get_index(_admin=Depends(require_admin)):
    from .retrieval.index import BACKENDS
    return {"current": INDEX.stats()["vector_index"], "options": BACKENDS}


@app.post("/api/settings/index")
async def set_index(body: IndexIn, admin=Depends(require_admin)):
    """Switch the vector index type for every agent index (FAISS Flat, FAISS HNSW, IVF or NumPy) and rebuild."""
    t = time.time()
    stats = await asyncio.to_thread(INDEX.set_backend, body.kind)
    db.audit("vector_index_changed", body.kind, admin["id"])
    return {"ok": True, "index": stats, "rebuild_ms": int((time.time() - t) * 1000)}


@app.post("/api/settings/keys")
async def set_keys(body: KeysIn, admin=Depends(require_admin)):
    save_keys(body.gemini, body.groq)
    for p in CHAIN.providers:
        p.breaker.ok()
    db.audit("api_keys_changed", ",".join(k for k, v in (("gemini", body.gemini), ("groq", body.groq)) if v is not None),
             admin["id"])
    return {"ok": True, "configured": CHAIN.configured()}


@app.post("/api/settings/test")
async def test_providers(_admin=Depends(require_admin)):
    """Sends a tiny request to each available provider and reports what happened."""
    out = []
    ready = set(CHAIN.configured())
    for p in CHAIN.providers:
        if p.name not in ready:
            out.append({"provider": p.name, "ok": False,
                        "detail": "not running on this computer" if p.name == "ollama" else "no API key"})
            continue
        t = time.time()
        try:
            r = await CHAIN.generate('Reply with JSON {"ok": true}', "ping", prefer=p.name)
            out.append({"provider": p.name, "ok": r.provider == p.name, "model": r.model,
                        "ms": int((time.time() - t) * 1000),
                        "detail": "ok" if r.provider == p.name else f"fell back to {r.provider}", "events": r.events})
        except Exception as e:  # noqa: BLE001
            out.append({"provider": p.name, "ok": False, "detail": str(e)[:200], "events": getattr(e, "events", [])})
    return out


@app.get("/api/logs")
async def logs(limit: int = 50, _admin=Depends(require_admin)):
    cols = [db.query_log.c[n] for n in ("id", "created_at", "question", "confidence", "confidence_label",
                                        "agents", "provider", "degraded", "abstained", "latency_ms",
                                        "cached_from", "gold_id", "live_score", "feedback")]
    with db.engine().connect() as c:
        rs = c.execute(select(*cols).order_by(db.query_log.c.id.desc()).limit(min(limit, 500))).all()
    return [dict(r._mapping) for r in rs]


@app.get("/api/audit")
async def audit_log(limit: int = 100, _admin=Depends(require_admin)):
    with db.engine().connect() as c:
        rs = c.execute(select(db.audit_log).order_by(db.audit_log.c.id.desc()).limit(min(limit, 500))).all()
    return [dict(r._mapping) for r in rs]


# ------------------------------------------------------------------ evaluation and experiments
@app.post("/api/eval/run")
async def eval_run(body: EvalIn, bg: BackgroundTasks, _admin=Depends(require_admin)):
    if runner.status()["active"]:
        raise HTTPException(409, "An evaluation is already running.")
    bg.add_task(runner.run_eval, "manual", body.limit, body.retrieval_only, 2.0 if CHAIN.configured() else 0.0,
                lambda *_: None)
    return {"started": True, "questions": len(runner.load_gold()[: body.limit] if body.limit else runner.load_gold())}


@app.get("/api/eval/status")
async def eval_status():
    return runner.status()


@app.get("/api/eval/runs")
async def eval_runs(_admin=Depends(require_admin)):
    return runner.history()


@app.get("/api/eval/runs/{run_id}")
async def eval_run_detail(run_id: int, _admin=Depends(require_admin)):
    r = runner.get_run(run_id)
    if not r:
        raise HTTPException(404)
    return r


@app.get("/api/eval/gold")
async def eval_gold(_admin=Depends(require_admin)):
    return runner.load_gold()


@app.get("/api/eval/candidates")
async def eval_candidates(status: str = "pending", _admin=Depends(require_admin)):
    return dataset.list_candidates(status)


@app.post("/api/eval/candidates")
async def eval_add_candidate(body: ApproveIn, _admin=Depends(require_admin)):
    if not body.question:
        raise HTTPException(400, "Please type a question.")
    return {"id": dataset.add_candidate("manual", body.question, body.answer or "", body.doc_ids or [],
                                        body.key_facts or [])}


@app.post("/api/eval/candidates/{cid}/approve")
async def eval_approve(cid: int, body: ApproveIn, _admin=Depends(require_admin)):
    entry = dataset.approve(cid, body.model_dump())
    await asyncio.to_thread(orchestrator.MEMORY.load)
    return entry


@app.post("/api/eval/candidates/{cid}/reject")
async def eval_reject(cid: int, _admin=Depends(require_admin)):
    dataset.reject(cid)
    return {"ok": True}


@app.get("/api/experiments")
async def experiments(_admin=Depends(require_admin)):
    """Results of the comparison experiments (scripts/experiments.py): with vs without context,
    index types, vector databases, ranking consistency, local model quality."""
    from .evaluation.stats_page import load_experiments
    return load_experiments(Path(settings.eval_dir) / "experiments")


# ------------------------------------------------------------------ frontend (built React app)
DIST = ROOT / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    async def spa(path: str):
        f = (DIST / path).resolve()
        if path and f.is_file() and DIST.resolve() in f.parents:      # no path traversal outside dist/
            return FileResponse(f)
        return FileResponse(DIST / "index.html")


_ = current_user  # re-exported for tests
