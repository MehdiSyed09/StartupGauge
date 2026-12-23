"""StartupGauge API (FastAPI). Start it with Start_StartupGauge.bat, then open http://localhost:8000"""
from __future__ import annotations

import asyncio
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import auth, chat, lab, orgkb, quality
from .agents import orchestrator
from .background import run_later
from .config import ROOT, settings
from .evaluation import monitor, runner, scheduler
from .llm.providers import CHAIN
from .module1 import console, uploads, workspaces
from .profile import routes as profile
from .retrieval import models
from .retrieval.index import INDEX
from .routes import ask, documents, evaluation, system
from .store import backup, db


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    INDEX.load()
    if INDEX.rows:
        await asyncio.to_thread(models.embedder)        # load models once, so the first question is fast
        await asyncio.to_thread(models.reranker)
        await asyncio.to_thread(orchestrator.warm_up)
    run_later(asyncio.to_thread(backup.back_up), "daily copy of the database")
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


# The page may run only its own scripts and the Google sign-in button: injected code does not start
CSP = ("default-src 'self'; script-src 'self' https://accounts.google.com; style-src 'self' 'unsafe-inline' https://accounts.google.com; "
       "img-src 'self' data: https:; font-src 'self' data:; connect-src 'self' https://accounts.google.com; "
       "frame-src https://accounts.google.com; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    try:
        resp = await call_next(request)
    except Exception:  # noqa: BLE001 - a fault nobody foresaw: a plain message for the reader, the details in the server window
        ref = uuid.uuid4().hex[:8]
        logging.getLogger("startupgauge").exception("Error %s at %s %s", ref, request.method, request.url.path)
        resp = JSONResponse({"detail": f"Something went wrong on our side. Please try again. Reference: {ref}"}, status_code=500)
    # Google sign-in on http://localhost needs this referrer policy (Google Identity Services docs)
    resp.headers["Referrer-Policy"] = "no-referrer-when-downgrade"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    if resp.headers.get("content-type", "").startswith("text/html") and request.url.path not in ("/docs", "/redoc"):
        resp.headers["Content-Security-Policy"] = CSP
    resp.headers["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"
    return resp


for part in (
    auth, profile, chat, ask, documents,      # everyone who is signed in
    workspaces, uploads,                      # organizations: members, invites, plans, private files
    quality,                                  # problem questions: super admin (all), organization admins (their own)
    console, system, evaluation, monitor, lab,  # super admin
):
    app.include_router(part.router)


@app.get("/api/health")
async def health(user: dict | None = Depends(auth.current_user)):
    if not user or user.get("role") != "admin":     # error texts, models and schedules are for the super admin
        return {"status": "ok", "index": {"documents": INDEX.stats()["documents"]},
                "providers": [{k: p[k] for k in ("provider", "configured", "status")} for p in CHAIN.health()]}
    return {"status": "ok", "index": INDEX.stats(), "providers": CHAIN.health(),
            "next_weekly_eval": scheduler.next_run(), "eval_running": runner.status()}


# ------------------------------------------------------------------ frontend (built React app)
DIST = ROOT / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    async def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Unknown address.")
        f = (DIST / path).resolve()
        if path and f.is_file() and DIST.resolve() in f.parents:      # no path traversal outside dist/
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
