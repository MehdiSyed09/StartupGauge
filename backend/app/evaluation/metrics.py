"""Evaluation metrics.

RETRIEVER (did we find the right passages?)          GENERATOR (is the answer right and grounded?)
  Hit@k        any relevant passage in the top k        Faithfulness   share of answer sentences supported by
  Recall@k     share of gold pages found in top k                       the cited passages (verifier)
  Precision@k  share of the top k that are relevant     Correctness    share of reference key facts present
  MRR          1 / rank of the first relevant passage                   (+ LLM judge score when available)
  nDCG@k       rank-aware quality of the whole list     Relevancy      similarity of answer to question
  Routing acc. the right specialist was consulted       Citation prec. share of cited passages that are relevant
                                                        Abstention     says "not found" for out-of-scope
                                                                       questions, answers in-scope ones
A passage is relevant when it comes from a gold document and (if pages are given) overlaps a gold page.
"""
from __future__ import annotations

import math
import statistics


def is_relevant(p: dict, g: dict) -> bool:
    if p["doc_id"] not in g.get("gold_docs", []):
        return False
    pages = g.get("gold_pages")
    if not pages:
        return True
    lo, hi = p["page_start"], p["page_end"]
    return any(lo - 1 <= pg <= hi + 1 for pg in pages)


def retrieval_metrics(passages: list[dict], g: dict, k: int) -> dict:
    top = passages[:k]
    rel = [is_relevant(p, g) for p in top]
    first = next((i for i, r in enumerate(rel, start=1) if r), None)
    gold_units = set((d, pg) for d in g.get("gold_docs", []) for pg in (g.get("gold_pages") or [None]))
    found = set()
    for p in top:
        for d, pg in gold_units:
            if p["doc_id"] == d and (pg is None or p["page_start"] - 1 <= pg <= p["page_end"] + 1):
                found.add((d, pg))
    dcg = sum(1 / math.log2(i + 1) for i, r in enumerate(rel, start=1) if r)
    ideal = sum(1 / math.log2(i + 1) for i in range(1, min(len(gold_units), k) + 1)) or 1.0
    return {
        "hit@1": float(bool(rel[:1] and rel[0])),
        "hit@3": float(any(rel[:3])),
        f"hit@{k}": float(any(rel)),
        f"recall@{k}": len(found) / len(gold_units) if gold_units else 0.0,
        f"precision@{k}": sum(rel) / len(top) if top else 0.0,
        "mrr": 1 / first if first else 0.0,
        f"ndcg@{k}": min(dcg / ideal, 1.0),
        "first_relevant_rank": first,
    }


def summarize(values: list[float]) -> float | None:
    vals = [v for v in values if v is not None]
    return round(statistics.mean(vals), 4) if vals else None


def percentile(values: list[float], q: float) -> float | None:
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    i = min(len(vals) - 1, max(0, int(round(q * (len(vals) - 1)))))
    return vals[i]
