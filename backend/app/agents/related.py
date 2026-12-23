"""RELATED QUESTIONS (part of the recommender): what to ask next, after an answer.

Only questions we KNOW the documents can answer are suggested: the agents' own examples, the hand-checked test set
and the questions of the compliance rules. The closest ones by meaning are shown, but never a rewording of what was
just asked. No AI call; about 1 ms.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

import numpy as np

from ..config import settings
from ..retrieval import models
from .registry import AGENTS

TOO_CLOSE, TOO_FAR = 0.93, 0.83          # cosine on multilingual-e5: above = the same question, below = another topic


@lru_cache(maxsize=1)                       # returned only when complete, see router.py
def _pool() -> tuple[list[str], np.ndarray, list[str | None]]:
    """The questions we know we can answer, their vectors, and the agent each belongs to."""
    from ..profile.rules import RULES_BY_ID
    owner = {q: a.key for a in AGENTS.values() for q in a.examples}
    qs = list(owner) + [q for r in RULES_BY_ID.values() for q in r.questions]
    gold = Path(settings.eval_dir) / "gold.jsonl"
    if gold.exists():
        for line in gold.read_text(encoding="utf-8").splitlines():
            g = json.loads(line) if line.strip() else {}
            if g.get("answerable", True) and g.get("question"):
                qs.append(g["question"])
                owner[g["question"]] = g.get("domain")
    qs = list(dict.fromkeys(q for q in qs if q.isascii()))
    return qs, models.embed_texts_plain(qs), [owner.get(q) for q in qs]


def related(q_vec: np.ndarray, asked: list[str], n: int = 3) -> list[str]:
    qs, vecs, _ = _pool()
    sims = vecs @ q_vec
    key = lambda t: re.sub(r"[^a-z0-9 ]", "", t.lower()).strip()  # noqa: E731
    skip = {key(a) for a in asked}
    if len(asked) > 1:                                      # a message with several questions: none of its parts again
        near = vecs @ models.embed_texts_plain(asked).T
        skip |= {key(qs[i]) for i in np.where(near.max(axis=1) >= TOO_CLOSE)[0]}
    out: list[int] = []
    for i in np.argsort(-sims):
        if sims[i] < TOO_FAR or len(out) == n:
            break
        if sims[i] >= TOO_CLOSE or key(qs[i]) in skip or any(float(vecs[i] @ vecs[j]) >= TOO_CLOSE for j in out):
            continue
        out.append(int(i))
    return [qs[i] for i in out]


# a question about one line of business is only useful to someone who asked about that business
_SPECIFIC = set("health medical medicine drap drug food halal payment crypto virtual asset device bluetooth sim telecom pta factory "
                "gem board listing pitch deck investor investors ai game gaming animation bpo telecommunication telecommunications environmental "
                "construction balochistan partnership false".split())


def _fits(q: str, topic: str) -> bool:
    words = lambda t: set(re.findall(r"[a-z]+", t.lower()))  # noqa: E731
    return not (words(q) & _SPECIFIC) - words(topic)


def closest_per_agent(q_vec: np.ndarray, agents: list[str], topic: str) -> list[str]:
    """For the offline research plan: the closest known-answerable question of each of these specialists."""
    qs, vecs, own = _pool()
    sims = vecs @ q_vec
    out = []
    for a in agents:
        mine = [i for i, o in enumerate(own) if o == a and _fits(qs[i], topic)]
        if mine:
            out.append(qs[max(mine, key=lambda i: float(sims[i]))])
    return out
