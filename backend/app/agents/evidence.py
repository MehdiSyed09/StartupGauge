"""EVIDENCE FIRST: search every document, let the router nudge, and let the evidence choose the agents.

Before (until December 2026) the router picked one or two specialists and only THEIR documents were searched. On 301
realistic questions it picked the wrong specialist for 19%, and the right document was then never searched. The 50-question
test set had hidden this, because the router's examples were written next to it.

Now:
  1. search   all documents, one ranking (cheaper too: one reranking pass instead of one per agent)
  2. nudge    passages from the specialists the router chose get a small bonus, enough to settle close calls only
  3. assign   the specialist who OWNS the best passage leads; a second one joins if it owns at least 2 of the final passages

Held-out half of the questions: right passage in the top 6 from 0.76 to 0.95, right specialist from 0.77 to 0.97.
"""
from __future__ import annotations

import asyncio

from ..background import heavy
from ..config import settings
from ..retrieval.expand import expand
from ..retrieval.hybrid import retrieve
from ..retrieval.index import INDEX
from ..retrieval.multiquery import fuse, interleave
from .registry import AGENTS
from .router import route


def owners(p: dict) -> list[str]:
    """The specialists a passage belongs to (a document can belong to two)."""
    row = INDEX.rows[p["idx"]] if 0 <= p["idx"] < len(INDEX.rows) else {}
    return [d for d in (row.get("domains") or [p["domain"]]) if d in AGENTS] or [p["domain"]]


def find(search_q: str, rerank_q: str | None, agents: list[str], k: int | None = None, dense_only: bool = False,
         keywords: bool | None = None) -> tuple[list[dict], dict]:
    return retrieve(search_q, None, k, rerank_q, None, dense_only, prefer=agents, keywords=keywords)


def assign(passages: list[dict], routed: list[str]) -> dict[str, list[dict]]:
    """agent -> its passages, the leading agent first. Every passage goes to somebody: nothing found is thrown away."""
    if not passages:
        return {}
    pick = lambda p: next((a for a in routed if a in owners(p)), owners(p)[0])  # noqa: E731
    groups: dict[str, list[dict]] = {}
    for p in passages:
        groups.setdefault(pick(p), []).append(p)
    lead = pick(passages[0])
    others = sorted((a for a in groups if a != lead and len(groups[a]) >= 2), key=lambda a: -len(groups[a]))
    team = [lead] + others[: settings.router_max_agents - 1]
    out: dict[str, list[dict]] = {a: [] for a in team}
    for p in passages:
        a = pick(p)
        out[a if a in out else lead].append(p)
    return out


def top_score(passages: list[dict]) -> float:
    return max((p["rerank"] for p in passages), default=-99.0)


async def find_parts(parts: list[str], k: int, dense_only: bool = False) -> tuple[list[dict], list[str], list[str]]:
    """Two questions in one message: each part is routed and searched on its own.
    Returns the merged passages, the agents of all parts, and the parts for which nothing was found."""
    async def one(q: str):
        e = expand(q)
        r = await asyncio.to_thread(route, e)
        ps, _ = await heavy(find, e, None, r["agents"], settings.top_k_final, dense_only)
        return [dict(p, part=q) for p in ps], r["agents"]

    found = await asyncio.gather(*(one(q) for q in parts))
    ok = [ps for ps, _ in found if top_score(ps) >= settings.abstain_rerank_logit]
    missing = [q for q, (ps, _) in zip(parts, found) if top_score(ps) < settings.abstain_rerank_logit]
    agents = list(dict.fromkeys(a for ps, ag in found for a in (assign(ps, ag) if ps else {})))
    return interleave(ok, k), agents, missing


async def find_reworded(wordings: list[str], imagined: str, first: list[dict], agents: list[str], k: int) -> list[dict]:
    """Knowledge escalation: search with other wordings (RAG-Fusion) and with an imagined passage (HyDE), then merge.
    Every wording is judged against itself, so a question in Roman Urdu gets a fair score from the English reranker. The
    imagined passage too: it is written like a law, and the reranker knows a law by its words, not by everyday ones."""
    jobs = [heavy(find, expand(w), None, agents, k) for w in wordings]
    if imagined:
        jobs.append(heavy(find, imagined, imagined[:300], agents, k))
    lists = [ps for ps, _ in await asyncio.gather(*jobs)]
    return fuse([first] + lists, k)
