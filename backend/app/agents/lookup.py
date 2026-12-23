"""SECTION LOOKUP: "What does section 21 of the Companies Act say?" is a page to open, not a search to run.

Meaning search is poor at exact references: "section 30" sits close to every other section number. When a question names a
section and a law, that section is read straight from the statute map (retrieval/statutes.py) and put before the search
results. If the law has no such section, the answer says so instead of offering a neighbour.

It also follows pointers: when the best passage says "in accordance with section 39", the writer gets section 39 too,
provided it helps with the question.
"""
from __future__ import annotations

import re

from ..config import settings
from ..retrieval import models
from ..retrieval.index import INDEX
from ..retrieval.statutes import STATUTES, Section, references

_ASKED = re.compile(r"\b(?:sections?|sec\.?|s\.|dafa)\s*(\d{1,3}[A-Z]{0,2})\b(?!\s*(?:%|days?|years?|months?))|دفعہ\s*(\d{1,3})", re.I)
_FILLER = {"act", "ordinance", "rules", "regulations", "amended", "pakistan", "website", "the", "and", "of", "on", "for", "as", "fbr",
           "updated", "april", "february", "feb", "to"}
_NICKNAMES = {"peca": "peca_2016", "eto": "electronic_transactions_ordinance_2002", "ito": "income_tax_ordinance_2001",
              "fema": "foreign_exchange_regulation_act_1947", "fera": "foreign_exchange_regulation_act_1947",
              "harassment act": "workplace_harassment_act_2010", "money laundering": "aml_act_2010", "aml": "aml_act_2010",
              "crypto": "virtual_assets_act_2026", "electronic crimes": "peca_2016", "company act": "companies_act_2017",
              "drap": "drap_act_2012", "psqca": "psqca_act_1996", "stza": "stza_act_2021", "llp": "llp_act_2017", "eobi": "eobi_act_1976"}
LOOKUP_SCORE = 6.0                 # on the reranker's scale: an exact reference beats any similar passage


def _law_words(title: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", title.lower()) if w not in _FILLER}


def named_law(text: str) -> str | None:
    """The document a text names: "the Companies Act", "PECA", "income tax ordinance"."""
    low = text.lower()
    for nick, doc in _NICKNAMES.items():
        if re.search(rf"\b{nick}\b", low):
            return doc
    said = set(re.findall(r"[a-z]{3,}", low))
    best, score = None, (0.0, 0)
    for d in INDEX.documents:
        words = _law_words(d["title"])
        if not words or d.get("status") == "removed":
            continue
        hit = len(words & said)
        s = (hit / len(words), hit)
        if s[0] >= 0.99 and s > score:
            best, score = d["doc_id"], s
    return best


def asked_section(question: str) -> str | None:
    m = _ASKED.search(question)
    return (m[1] or m[2]).upper() if m else None


def _rows(s: Section, question: str, most: int) -> list[dict]:
    """The passages a section is printed in, in reading order. Of a long section: its start and the parts that fit the question."""
    rows = [r for r in STATUTES.docs[s.doc_id].rows
            if (x := STATUTES.section_at(r, 0)) and x.no == s.no or r["idx"] == s.first_idx]
    if len(rows) <= most:
        return rows
    scored = sorted(zip(models.rerank_scores(question, [r["text"] for r in rows[1:]]), range(1, len(rows))), reverse=True)
    return [rows[0]] + [rows[i] for i in sorted(i for _, i in scored[: most - 1])]


def as_passage(row: dict, score: float, **extra) -> dict:
    return {**{k: row[k] for k in ("idx", "chunk_id", "doc_id", "title", "domain", "section", "page_start", "page_end", "text", "header")},
            "rerank": score, "rrf": 0.0, "dense_rank": None, "bm25_rank": None, "dense_sim": 0.0, **extra}


def look_up(question: str, context: str = "", most: int = 3) -> dict | None:
    """None when the question names no section or no known law. Otherwise {"section", "passages"}, or {"missing": reason}."""
    no = asked_section(question)
    doc_id = no and (named_law(question) or named_law(context))
    if not doc_id:
        return None
    s = STATUTES.find(doc_id, no)
    if s:
        return {"section": s.label, "doc_id": doc_id,
                "passages": [as_passage(r, LOOKUP_SCORE, looked_up=True) for r in _rows(s, question, most)]}
    numbers = [int(re.match(r"\d+", x.no)[0]) for x in STATUTES.sections(doc_id) if x.no[0].isdigit()]
    title = next(d["title"] for d in INDEX.documents if d["doc_id"] == doc_id)
    if len(numbers) >= 10 and int(re.match(r"\d+", no)[0]) > max(numbers):
        return {"missing": f"The copy of {title} in our library ends at section {max(numbers)}, so it has no section {no}."}
    return None                                    # possibly a heading the map could not read: search as usual


def follow_pointers(question: str, passages: list[dict]) -> list[dict]:
    """The one section that the best passages point to and that helps most with the question, as an extra passage."""
    if not settings.follow_references:
        return []
    have = {p["idx"] for p in passages}
    options: list[tuple[Section, dict]] = []
    for p in sorted(passages, key=lambda x: -x["rerank"])[:2]:
        if p.get("file_id") or p["rerank"] < settings.escalate_below_logit:
            continue
        for no in references(p["text"])[:6]:
            s = STATUTES.find(p["doc_id"], no)
            if s and s.first_idx not in have:
                options.append((s, p))
    if not options:
        return []
    scores = models.rerank_scores(question, [f"{s.label}\n{STATUTES.text(s, 1200)}" for s, _ in options])
    best = max(range(len(options)), key=lambda i: scores[i])
    if scores[best] < settings.reference_min_logit:
        return []
    s, p = options[best]
    return [as_passage(INDEX.rows[s.first_idx], round(scores[best], 3), pointed_from=p["idx"])]
