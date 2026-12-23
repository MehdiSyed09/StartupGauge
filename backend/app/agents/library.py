"""LIBRARIAN: questions about the library itself ("which tax laws do you have?") are answered from the list of documents.

Searching the passages for such a question returns random pages that happen to talk about "documents" and "forms".
"""
from __future__ import annotations

import re

from ..retrieval.authority import label_of
from ..retrieval.index import INDEX
from .registry import AGENTS, agent_of

_ABOUT = re.compile(
    r"\b(?:which|what|list|show|how many)\b[^?.]{0,40}\b(?:documents?|laws?|acts?|sources?|files|books|library)\b[^?.]{0,30}"
    r"\b(?:do you (?:have|use|know|cover|search|read)|(?:are|is) (?:in|inside) (?:your|the) (?:library|knowledge base|system)|you (?:have|use|cover))\b"
    r"|\bdo you have (?:the |any )?[^?.]{0,60}\b(?:act|ordinance|documents?|laws?)\b[^?.]{0,30}\??$"
    r"|\b(?:your|the) (?:sources|library|knowledge base|documents)\s*\??$", re.I)
_TOPIC = {"tax": r"\btax|fbr|customs|excise|sales tax", "legal": r"\bcompan|labou?r|employ|contract|trade ?mark|copyright|corporate|legal",
          "digital": r"\bdigital|data|cyber|fintech|telecom|crypto|payment|\bai\b", "standards": r"\bstandard|quality|security|health|medicine|halal|environment",
          "marketing": r"\bmarket|sector|industry", "funding": r"\bfund|invest|raise"}


def is_about_library(q: str) -> bool:
    return bool(_ABOUT.search(q)) and len(q.split()) <= 16


def answer(q: str) -> str:
    docs = [d for d in INDEX.documents if d.get("status") != "removed"]
    topics = [k for k, rx in _TOPIC.items() if re.search(rx, q, re.I)] or list(AGENTS)
    out = [f"The library holds {len(docs)} documents and {len([r for r in INDEX.rows if r.get('active') is not False]):,} passages."
           if len(topics) == len(AGENTS) else ""]
    for k in topics:
        mine = sorted((d for d in docs if k in (d.get("domains") or [d["domain"]])), key=lambda d: (label_of(d["title"]) != "Law or regulation", d["title"]))
        most = 4 if len(topics) == len(AGENTS) else 14
        out.append(f"**{agent_of(k).name}** ({len(mine)} documents)\n\n" + "\n".join(f"- {d['title']}" for d in mine[:most])
                   + (f"\n- and {len(mine) - most} more" if len(mine) > most else ""))
    return "\n\n".join(x for x in out if x)
