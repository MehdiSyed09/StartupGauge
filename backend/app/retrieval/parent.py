"""PARENT CONTEXT (small-to-big retrieval): search small passages, read bigger ones.

Small passages are easier to FIND, but the sentence before or after often holds the condition or the number the answer
needs. So the best passages are given to the AI writer together with the text next to them, from the SAME section of the
same document only. This is our version of contextual retrieval: Anthropic's paper adds context to every passage with an
AI model before indexing; we index every passage with its document title and section, and add the neighbours at reading time,
which needs no AI calls and works offline.

The verifier checks the answer against the same extended text, so a fact taken from a neighbour is still verified.
"""
from __future__ import annotations

from ..config import settings
from .index import INDEX


def _neighbour(p: dict, step: int) -> dict | None:
    i = p["idx"] + step
    if not 0 <= i < len(INDEX.rows):            # an organization's passages have their own numbering: no neighbours
        return None
    r = INDEX.rows[i]
    return r if r["doc_id"] == p["doc_id"] and r.get("section") == p.get("section") and r.get("active") is not False else None


def with_parents(passages: list[dict]) -> list[dict]:
    """Copies of the passages; the best ones carry `before` and `after` text and the pages that text comes from."""
    if not settings.parent_context:
        return passages
    have = {p["idx"] for p in passages}
    best = {p["idx"] for p in sorted(passages, key=lambda p: -p["rerank"])[: settings.parent_passages]}
    out, n = [], settings.parent_chars
    for p in passages:
        q = dict(p)
        if p["idx"] in best:
            a, b = _neighbour(p, -1), _neighbour(p, 1)
            if a and a["idx"] not in have:
                q["before"] = a["text"][-n:].split(" ", 1)[-1] if len(a["text"]) > n else a["text"]
                q["context_start"] = a["page_start"] if len(a["text"]) <= n else a["page_end"]
            if b and b["idx"] not in have:
                q["after"] = b["text"][:n].rsplit(" ", 1)[0] if len(b["text"]) > n else b["text"]
                q["context_end"] = b["page_start"] if len(b["text"]) > n else b["page_end"]
        out.append(q)
    return out


def full_text(p: dict) -> str:
    return " ".join(x for x in (p.get("before"), p["text"], p.get("after")) if x)
