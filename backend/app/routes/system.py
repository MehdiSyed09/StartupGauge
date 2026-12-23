"""The super admin's technical settings: AI keys, the vector index, the question log and the audit log."""
from __future__ import annotations

import asyncio
import time

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import security as sec
from ..auth import require_admin
from ..config import settings
from ..llm.providers import CHAIN, load_keys, save_keys
from ..retrieval.index import BACKENDS, INDEX
from ..store import db

router = APIRouter()


class IndexIn(BaseModel):
    kind: str = Field(pattern="^(faiss_flat|hnsw|ivf|flat)$")


class KeysIn(BaseModel):
    gemini: str | None = Field(default=None, max_length=200)
    groq: str | None = Field(default=None, max_length=200)


@router.get("/api/settings")
async def get_settings(_admin=Depends(require_admin)):
    keys = load_keys()
    return {"keys": {"gemini": sec.mask(keys.get("gemini")), "groq": sec.mask(keys.get("groq"))},
            "keys_encrypted": True, "vector_store": settings.vector_store, "vector_index": settings.vector_index,
            "embed_model": settings.embed_model, "rerank_model": settings.rerank_model,
            "gemini_models": settings.gemini_models, "groq_models": settings.groq_models,
            "ollama_models": settings.ollama_models, "params": settings.scaling_params(),
            "eval_schedule_cron": settings.eval_schedule_cron, "google_sign_in": bool(settings.google_client_id)}


@router.get("/api/settings/index")
async def get_index(_admin=Depends(require_admin)):
    return {"current": INDEX.stats()["vector_index"], "options": BACKENDS}


@router.post("/api/settings/index")
async def set_index(body: IndexIn, admin=Depends(require_admin)):
    """Switch the vector index type for every agent index (FAISS Flat, FAISS HNSW, IVF or NumPy) and rebuild."""
    t = time.time()
    stats = await asyncio.to_thread(INDEX.set_backend, body.kind)
    db.audit("vector_index_changed", body.kind, admin["id"])
    return {"ok": True, "index": stats, "rebuild_ms": int((time.time() - t) * 1000)}


@router.post("/api/settings/keys")
async def set_keys(body: KeysIn, admin=Depends(require_admin)):
    save_keys(body.gemini, body.groq)
    for p in CHAIN.providers:
        p.breaker.ok()
    db.audit("api_keys_changed", ",".join(k for k, v in (("gemini", body.gemini), ("groq", body.groq)) if v is not None),
             admin["id"])
    return {"ok": True, "configured": CHAIN.configured()}


@router.post("/api/settings/test")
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


@router.get("/api/logs")
async def logs(limit: int = 50, _admin=Depends(require_admin)):
    cols = [db.query_log.c[n] for n in ("id", "created_at", "question", "confidence", "confidence_label",
                                        "agents", "provider", "degraded", "abstained", "latency_ms",
                                        "cached_from", "gold_id", "live_score", "feedback")]
    with db.engine().connect() as c:
        rs = c.execute(select(*cols).order_by(db.query_log.c.id.desc()).limit(min(limit, 500))).all()
    return [dict(r._mapping) for r in rs]


@router.get("/api/audit")
async def audit_log(limit: int = 100, _admin=Depends(require_admin)):
    with db.engine().connect() as c:
        rs = c.execute(select(db.audit_log).order_by(db.audit_log.c.id.desc()).limit(min(limit, 500))).all()
    return [dict(r._mapping) for r in rs]
