"""Step 4 of RAG - RETRIEVE: hybrid search + reranking.

  1. dense (meaning) search   -> top 40
  2. keyword (BM25) search    -> top 40
  3. Reciprocal Rank Fusion   -> one list (robust: a passage found by both rises to the top)
  4. cross-encoder rerank     -> reads question + passage together, top 30 rescored
  5. diversity                -> at most 3 passages from one document
"""
from __future__ import annotations

import time

from ..config import settings
from . import models
from .index import INDEX


def rrf(lists: list[list[tuple[int, float]]], k: int) -> list[tuple[int, float]]:
    scores: dict[int, float] = {}
    for lst in lists:
        for rank, (idx, _) in enumerate(lst):
            scores[idx] = scores.get(idx, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores.items(), key=lambda x: (-x[1], x[0]))


def retrieve(query: str, domains: list[str] | None = None, k_final: int | None = None,
             rerank_query: str | None = None, rerank_depth: int | None = None,
             dense_only: bool = False, prefer: list[str] | None = None,
             keywords: bool | None = None) -> tuple[list[dict], dict]:
    """dense_only: used for Urdu questions when no AI model can translate them. The multilingual
    embedding matches Urdu to English text by meaning; the keyword index and the English reranker
    are skipped, and the score shown is the meaning-similarity on the reranker's scale.
    prefer: the router's agents; their passages get ROUTE_BONUS in the ranking (the shown score stays as it is).
    keywords: True adds the keyword search for this call, whatever SEARCH_MODE says."""
    k_final = k_final or settings.top_k_final
    t0 = time.time()
    qvec = models.embed_query(query)
    t1 = time.time()
    dense = INDEX.dense_search(qvec, settings.top_k_dense, domains)
    use_keywords = not dense_only and (settings.search_mode != "semantic" if keywords is None else keywords)
    kw = INDEX.keyword_search(query, settings.top_k_bm25, domains) if use_keywords else []
    t2 = time.time()
    fused = rrf([dense, kw], settings.rrf_k)[: rerank_depth or settings.top_k_rerank]
    dense_rank = {i: r + 1 for r, (i, _) in enumerate(dense)}
    kw_rank = {i: r + 1 for r, (i, _) in enumerate(kw)}
    dense_sim = dict(dense)
    rows = [INDEX.rows[i] for i, _ in fused]
    if dense_only:
        logits = [(dict(dense).get(i, 0.0) - settings.urdu_dense_floor) * 40 for i, _ in fused]
    else:
        logits = models.rerank_scores(rerank_query or query, [f"{r['header']}\n{r['text']}" for r in rows])
    t3 = time.time()
    cands = []
    for (idx, fscore), row, lg in zip(fused, rows, logits):
        cands.append({**{k: row[k] for k in ("idx", "chunk_id", "doc_id", "title", "domain", "section",
                                            "page_start", "page_end", "text", "header")},
                      "rerank": round(lg, 3), "rrf": round(fscore, 5),
                      "dense_rank": dense_rank.get(idx), "bm25_rank": kw_rank.get(idx),
                      "dense_sim": round(dense_sim.get(idx, 0.0), 4)})
    liked = set(prefer or [])
    bonus = lambda c: settings.route_bonus if liked & set(INDEX.rows[c["idx"]].get("domains") or [c["domain"]]) else 0.0  # noqa: E731
    cands.sort(key=lambda c: (-c["rerank"] - bonus(c), c["idx"]))        # stable tie-break -> same input, same output
    picked, per_doc = [], {}
    for c in cands:
        if per_doc.get(c["doc_id"], 0) >= settings.max_chunks_per_doc:
            continue
        per_doc[c["doc_id"]] = per_doc.get(c["doc_id"], 0) + 1
        picked.append(c)
        if len(picked) >= k_final:
            break
    timing = {"embed_ms": int((t1 - t0) * 1000), "search_ms": int((t2 - t1) * 1000),
              "rerank_ms": int((t3 - t2) * 1000), "candidates": len(fused)}
    return picked, timing
