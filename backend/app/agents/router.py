"""Orchestrator step 1 - ROUTE the question to the right specialist(s).

Deterministic (same question -> same agents), works offline, takes ~20 ms. Two signals:
  * intent    : similarity of the question to each agent's example questions
  * evidence  : which domains the best-matching passages in the whole corpus come from
Both are combined; a second agent is consulted only when it scores almost as high
(cross-domain questions such as "tax on software exports" -> Tax + Digital).
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np

from ..config import settings
from ..retrieval import models
from ..retrieval.hybrid import rrf
from ..retrieval.index import INDEX
from .registry import AGENTS


@lru_cache(maxsize=1)                       # returned only when complete: two first questions at once must not see half a table
def _exemplars() -> dict[str, np.ndarray]:
    return {k: models.embed_texts_plain([*a.examples, f"{a.name}: {a.covers}"]) for k, a in AGENTS.items()}


def route(question: str, prefer: list[str] | None = None) -> dict:
    """prefer: the agents that matter most for the founder's profile. They get a small bonus,
    so a close call goes their way, but a clearly different question still goes elsewhere."""
    ex = _exemplars()
    qv = models.embed_texts_plain([question])[0]
    intent = {k: float(np.max(v @ qv)) for k, v in ex.items()}

    qe = models.embed_query(question)
    kw = INDEX.keyword_search(question, 30) if settings.search_mode != "semantic" else []
    fused = rrf([INDEX.dense_search(qe, 30), kw], settings.rrf_k)[:20]
    vote = {k: 0.0 for k in AGENTS}
    for rank, (idx, _) in enumerate(fused):
        row = INDEX.rows[idx]
        doms = row.get("domains") or [row["domain"]]
        for d in doms:
            if d in vote:
                vote[d] += 1.0 / (rank + 2) / len(doms)
    tot = sum(vote.values()) or 1.0
    vote = {k: v / tot for k, v in vote.items()}

    lo, hi = min(intent.values()), max(intent.values())
    intent_n = {k: (v - lo) / (hi - lo) if hi > lo else 0.0 for k, v in intent.items()}
    combined = {k: 0.5 * intent_n[k] + 0.5 * vote[k] + (0.05 if prefer and k in prefer else 0.0) for k in AGENTS}
    ranked = sorted(combined, key=lambda k: (-combined[k], k))
    chosen = [ranked[0]]
    for k in ranked[1:settings.router_max_agents]:
        if combined[k] >= combined[ranked[0]] - settings.router_margin and vote[k] >= 0.15:
            chosen.append(k)
    return {
        "agents": chosen,
        "scores": {k: {"intent": round(intent[k], 3), "evidence": round(vote[k], 3),
                       "combined": round(combined[k], 3)} for k in ranked},
        "reason": (f"Best match: {AGENTS[chosen[0]].name} (combined score {combined[chosen[0]]:.2f})"
                   + (f"; also consulting {AGENTS[chosen[1]].name} because the question spans both areas"
                      if len(chosen) > 1 else "")),
    }
