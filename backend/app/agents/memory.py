"""Memory of past questions: the answer cache, the live comparison with the test set, and the question log."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import numpy as np
from sqlalchemy import func, insert, select, update

from ..config import settings
from ..retrieval import models
from ..retrieval.index import INDEX
from ..store import db

REUSE_CONFIDENCE = 0.6            # an answer below this is never reused for the next person


def cutoff() -> str:
    """Saved answers that nobody asked for since this moment are not reused: what matters stays, the rest expires."""
    return (dt.datetime.now() - dt.timedelta(days=settings.cache_expiry_days)).isoformat(timespec="seconds")


def _nearest(vectors: np.ndarray, vec: np.ndarray) -> tuple[int, float]:
    sims = vectors @ vec
    i = int(np.argmax(sims))
    return i, float(sims[i])


class QuestionMemory:
    """Past answered questions (for the answer cache) and the test set (for live checking)."""

    def __init__(self):
        self.log_ids: list[int] = []
        self.log_vecs = np.zeros((0, 384), dtype=np.float32)
        self.gold: list[dict] = []
        self.gold_vecs = np.zeros((0, 384), dtype=np.float32)

    def load(self) -> "QuestionMemory":
        q = db.query_log.c
        with db.engine().connect() as c:
            rows = c.execute(select(q.id, q.q_embedding).where(
                q.corpus_version == INDEX.version, q.abstained.is_(False), q.degraded.is_(False), q.cached_from.is_(None),
                q.confidence >= REUSE_CONFIDENCE, q.personalised.isnot(True),
                func.coalesce(q.last_used_at, q.created_at) >= cutoff())).all()
        rows = [r for r in rows if r.q_embedding]
        self.log_ids = [r.id for r in rows]
        self.log_vecs = (np.vstack([np.frombuffer(r.q_embedding, dtype=np.float32) for r in rows])
                         if rows else np.zeros((0, 384), dtype=np.float32))
        path = Path(settings.eval_dir) / "gold.jsonl"
        self.gold = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []
        if self.gold:
            self.gold_vecs = models.embed_texts_plain([g["question"] for g in self.gold])
        return self

    def add(self, log_id: int, vec: np.ndarray) -> None:
        self.log_ids.append(log_id)
        self.log_vecs = np.vstack([self.log_vecs, vec[None, :]])

    def nearest_log(self, vec) -> tuple[int | None, float]:
        if not self.log_ids:
            return None, 0.0
        i, sim = _nearest(self.log_vecs, vec)
        return self.log_ids[i], sim

    def nearest_gold(self, vec) -> tuple[dict | None, float]:
        if not self.gold:
            return None, 0.0
        i, sim = _nearest(self.gold_vecs, vec)
        return self.gold[i], sim


MEMORY = QuestionMemory()


def load_answer(log_id: int) -> dict | None:
    q = db.query_log.c
    with db.engine().connect() as c:
        r = c.execute(select(q.trace, q.created_at, q.last_used_at).where(q.id == log_id)).first()
    if not r or not r.trace or (r.last_used_at or r.created_at or "") < cutoff():
        return None                               # deleted or expired: the question is answered again from the documents
    with db.engine().begin() as c:                # used again: its days start over
        c.execute(update(db.query_log).where(q.id == log_id).values(last_used_at=db.now()))
    return dict(r.trace)


def record(result: dict, question: str, q_vec, user_id: str | None, *, cached_from: int | None = None, personal: bool = False,
           workspace_id: str | None = None) -> None:
    """Writes the question to the log. An answer that is general, confident and complete may be reused later."""
    try:
        vec = np.asarray(q_vec, dtype=np.float32)
        match = result.get("test_set_match") or {}
        route = result.get("route") or "in_scope"
        with db.engine().begin() as c:
            new_id = c.execute(insert(db.query_log).values(
                request_id=result["request_id"], created_at=db.now(), user_id=user_id, question=question,
                language=result["language"], answer=result["answer"], confidence=result["confidence"],
                confidence_label=result["confidence_label"], agents=[a["key"] for a in result["agents"]],
                provider=result["provider"], degraded=result["degraded"], abstained=result["not_found"],
                citations=[s["n"] for s in result["sources"] if s["used"]], trace=result,
                latency_ms=result["timings"].get("total_ms"), cached_from=cached_from, corpus_version=INDEX.version,
                gold_id=match.get("gold_id"), live_score=match.get("key_fact_score"), q_embedding=vec.tobytes(),
                personalised=personal, workspace_id=workspace_id, route=route)).inserted_primary_key[0]
        result["log_id"] = new_id
        if (cached_from is None and not personal and not result["not_found"] and not result["degraded"]
                and route == "in_scope" and result["confidence"] >= REUSE_CONFIDENCE):
            MEMORY.add(new_id, vec)
    except Exception as e:  # noqa: BLE001  - logging must never break answering
        print("log error:", type(e).__name__, e)
