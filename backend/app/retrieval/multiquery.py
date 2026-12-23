"""MULTI-QUERY RETRIEVAL: ask the documents the same thing in more than one way, and one thing at a time.

Two problems it solves:
  1. A question with two parts ("When is the first AGM, and how much stamp duty do I pay?") gets one search
     vector that sits between two topics, so one part is usually lost. -> DECOMPOSE: each part is routed and
     searched on its own, and the final list takes passages from every part in turn.
  2. A question worded unlike the law misses the right passage. -> REPHRASE: other wordings are searched too, and
     the lists are merged with Reciprocal Rank Fusion (this is what the literature calls RAG-Fusion).

Splitting works offline with rules (same question -> same parts). Rewording needs an AI model, so it runs only when
the first search was weak and a key is set (see agents/orchestrator.py, knowledge escalation).
"""
from __future__ import annotations

import re

from ..config import settings
from .hybrid import rrf

_W = (r"(?:what|when|where|which|who|whom|whose|why|how|is|are|am|do|does|did|can|could|should|must|will|"
      r"may|within how|under what)")
_JOIN = re.compile(rf"(?:\s*[,;]\s*|\s+)(?:and|also|and also|plus|as well as|aur|or)\s+(?={_W}\b)", re.I)
_URDU_JOIN = re.compile(r"؟\s+|\s+اور\s+(?=(?:کیا|کب|کتن|کون|کیسے|کہاں))")
_PRONOUN = re.compile(r"\b(it|its|they|them|their|this|that|those|these|there|one|after that|then|so|else)\b", re.I)
_VERBISH = re.compile(r"\b(is|are|do|does|did|can|could|should|must|will|may|have|has|need|get|give|say|apply|register|pay|file|"
                      r"include|cost|take|make|find|protect|start|hire|sell|raise)\b", re.I)


_THE = re.compile(r"\bthe ([a-z]{6,})\b", re.I)


def _refers_back(p: str, first: str) -> bool:
    """"For how long is a trade mark registered, and can the registration be renewed?": "the registration" means the one
    in the first half, so alone the second half would find the renewal of something else."""
    seen = {w[:6] for w in re.findall(r"[a-z]{6,}", first.lower())}
    return any(w[:6].lower() in seen for w in _THE.findall(p) if w.lower() != "company")


def split_question(q: str) -> list[str]:
    """The separate questions inside one message, or [q] when it is one question. A second half that leans on the
    first ("..., and when after that?") is NOT cut off: alone it would search for nothing useful."""
    q = q.strip()
    parts: list[str] = []
    for piece in re.split(r"(?<=[?؟])\s+", q):
        piece = piece.strip()
        if not piece:
            continue
        parts += [p.strip(" ,;") for p in (_JOIN.split(piece) if not re.search(r"[؀-ۿ]", piece) else _URDU_JOIN.split(piece))]
    parts = [re.sub(r"^(also|and|plus),?\s+", "", p, flags=re.I) for p in parts if p]
    if len(parts) < 2:
        return [q]
    out: list[str] = []
    for p in parts:
        urdu = bool(re.search(r"[؀-ۿ]", p))
        alone = len(p.split()) >= 4 and not _PRONOUN.search(p) and (urdu or _VERBISH.search(p))
        if out and (not alone or _refers_back(p, out[-1])):
            out[-1] = f"{out[-1]} and {p}" if not out[-1].endswith(("?", "؟")) else f"{out[-1]} {p}"
        else:
            out.append(p)
    if len(out) < 2 or len(out[0].split()) < 4:
        return [q]
    out = [p[:1].upper() + p[1:] for p in out]
    return [p if p.endswith(("?", "؟")) else p + ("؟" if re.search(r"[؀-ۿ]", p) else "?")
            for p in out[: settings.max_subquestions]]


def interleave(lists: list[list[dict]], k: int) -> list[dict]:
    """Best passage of part 1, best of part 2, second best of part 1 ... without repeats, so no part is crowded out."""
    out, seen = [], set()
    for rank in range(max((len(x) for x in lists), default=0)):
        for x in lists:
            if rank < len(x) and x[rank]["idx"] not in seen:
                seen.add(x[rank]["idx"])
                out.append(x[rank])
                if len(out) >= k:
                    return out
    return out


def fuse(lists: list[list[dict]], k: int) -> list[dict]:
    """RAG-Fusion: merge the result lists of several wordings. A passage found by many wordings rises. The passage
    keeps its best reranker score, because the evidence gate and the confidence read that score."""
    best: dict[int, dict] = {}
    for x in lists:
        for p in x:
            if p["idx"] not in best or p["rerank"] > best[p["idx"]]["rerank"]:
                best[p["idx"]] = p
    order = rrf([[(p["idx"], 0.0) for p in x] for x in lists], settings.rrf_k)
    top = [best[i] for i, _ in order][: k * 2]
    return sorted(top, key=lambda p: (-p["rerank"], p["idx"]))[:k]
