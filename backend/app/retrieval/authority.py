"""SOURCE AUTHORITY: how much weight a document deserves, by what kind of document it is.

The law itself outranks a guide that explains the law, and a guide outranks a report. The kind is read from the title
(the manifest holds only official sources, see docs/DATA_POLICY.md), so a new document gets a kind with no setup.

Used in three places:
  * the AI writer sees the kind of every source, and is told to follow the stronger one when two disagree
  * the answer card shows the kind and each cited source's share of the evidence ("weight")
  * it is NOT used to reorder search results: tested on 421 questions, it made no difference (docs/ADVANCED_RAG.md)
"""
from __future__ import annotations

import math
import re

KINDS = {                     # kind -> (label, weight)
    "org": ("Your organization's document", 1.0),
    "law": ("Law or regulation", 1.0),
    "policy": ("Government policy", 0.85),
    "regulator": ("Regulator or government guide", 0.8),
    "standard": ("International standard", 0.8),
    "report": ("Report", 0.6),
    "guide": ("Startup guide", 0.5),
}
_LAW = re.compile(r"\b(act|ordinance|rules|regulations|rule book)\b", re.I)
_RULES = [
    ("guide", re.compile(r"y combinator|sba business guide|startup\.pk", re.I)),
    ("standard", re.compile(r"\b(nist|owasp|iso)\b", re.I)),
    ("report", re.compile(r"\b(report|analysis|issues paper|profile|sector in|presentation)\b", re.I)),
    ("law", _LAW),
    ("policy", re.compile(r"\bpolicy\b", re.I)),
]


def kind_of(title: str, domain: str = "") -> str:
    if domain == "org":
        return "org"
    for kind, rx in _RULES:
        if rx.search(title or ""):
            return kind
    return "regulator"


def label_of(title: str, domain: str = "") -> str:
    return "US guide, general advice only" if is_foreign(title) else KINDS[kind_of(title, domain)][0]


def year_of(title: str, domain: str = "") -> int | None:
    """The year of a report, guide or profile, so the reader knows how old its facts are. Laws are left out: the year in
    "Companies Act, 2017" is when it was passed, and the text is the amended one."""
    if kind_of(title, domain) not in ("report", "guide", "regulator"):
        return None
    years = re.findall(r"\b(?:19|20)\d\d\b", title or "")
    return int(years[-1]) if years else None


def is_foreign(title: str) -> bool:
    """Written for another country (the US small business guides): good for general advice, wrong for rules in Pakistan."""
    return bool(re.search(r"\bSBA\b", title or ""))


def weights(sources: list[dict]) -> dict[int, float]:
    """Share of the evidence each CITED source carries: relevance to the question x authority of the document."""
    raw = {s["n"]: max(1 / (1 + math.exp(-s["rerank"] / 2)), 0.02) * KINDS[kind_of(s["title"], s["domain"])][1]
           for s in sources if s.get("used")}
    total = sum(raw.values())
    return {n: round(v / total, 3) for n, v in raw.items()} if total else {}
