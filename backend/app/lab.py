"""RAG LAB (super admin): one question, every retrieval step in the open, and the same question through other set-ups.

  GET  /api/lab?q=...   how the question was split, expanded and routed; the top passages of each method side by side
                        (meaning only, keywords only, merged, reranked, final); which passages the reranker moved

Read-only: nothing is logged or cached and no AI model is called, so it can be used freely in a demo without internet.
"""
from __future__ import annotations

import asyncio
import time

from fastapi import APIRouter, Depends, Query

from .agents import evidence
from .agents.orchestrator import clean_output
from .agents.query_router import classify
from .agents.registry import agent_of
from .agents.router import route
from .auth import require_admin
from .config import settings
from .retrieval import models
from .retrieval.authority import label_of
from .retrieval.expand import expand
from .retrieval.hybrid import rrf
from .retrieval.index import INDEX
from .retrieval.multiquery import split_question

router = APIRouter(prefix="/api", tags=["lab"])


def _row(idx: int, score: float) -> dict:
    r = INDEX.rows[idx]
    return {"idx": idx, "title": r["title"], "section": r["section"], "domain": r["domain"], "pages": [r["page_start"], r["page_end"]],
            "text": clean_output(r["text"][:320].rsplit(" ", 1)[0] + (" ..." if len(r["text"]) > 320 else "")), "score": round(float(score), 3), "kind": label_of(r["title"], r["domain"])}


def inspect(q: str, top: int = 6) -> dict:
    t: dict = {}

    def timed(name, fn):
        a = time.perf_counter()
        out = fn()
        t[name] = round((time.perf_counter() - a) * 1000, 1)
        return out

    parts = split_question(q)
    e = expand(q)
    vec = timed("embed", lambda: models.embed_query(e))
    kind = classify(q, models.embed_texts_plain([q])[0], False, 0.0)
    routing = timed("route", lambda: route(e))
    dense = timed("meaning", lambda: INDEX.dense_search(vec, settings.top_k_dense))
    kw = timed("keyword", lambda: INDEX.keyword_search(e, settings.top_k_bm25))
    merged = rrf([dense, kw], settings.rrf_k)
    final, _ = timed("full_search", lambda: evidence.find(e, None, routing["agents"], top))
    if len(parts) > 1:
        final, _, _ = asyncio.run(evidence.find_parts(parts, top + 2))
    place = {i: n for n, (i, _) in enumerate(dense, 1)}
    chosen = [{**_row(p["idx"], p["rerank"]), "from": place.get(p["idx"]), "part": p.get("part")} for p in final]
    old = [p for a in routing["agents"] for p in evidence.retrieve(e, [a], top)[0]]      # the earlier design, for comparison
    old = sorted({p["idx"]: p for p in old}.values(), key=lambda p: -p["rerank"])[:top]
    return {
        "question": q, "parts": parts, "expanded": e if e != q else None,
        "kind": {"route": kind["route"], "label": kind["label"], "reason": kind["reason"]},
        "router": [{"key": k, "name": agent_of(k).name, "score": s["combined"], "chosen": k in routing["agents"]}
                   for k, s in routing["scores"].items()],
        "team": [agent_of(a).name for a in evidence.assign(final, routing["agents"])],
        "enough": evidence.top_score(final) >= settings.abstain_rerank_logit, "threshold": settings.abstain_rerank_logit,
        "methods": [
            {"key": "final", "rows": chosen},
            {"key": "meaning", "rows": [_row(i, s) for i, s in dense[:top]]},
            {"key": "keyword", "rows": [_row(i, s) for i, s in kw[:top]]},
            {"key": "merged", "rows": [_row(i, s) for i, s in merged[:top]]},
            {"key": "locked", "rows": [_row(p["idx"], p["rerank"]) for p in old]},
        ],
        "timings": t,
    }


@router.get("/lab")
def lab(q: str = Query(min_length=2, max_length=1000), _admin=Depends(require_admin)) -> dict:
    return inspect(q.strip())
