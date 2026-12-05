"""Keyword search (BM25) on its own, same router and agent indexes as scripts/experiments.py exp_ablation."""
from __future__ import annotations
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.config import settings  # noqa: E402
from app.evaluation import metrics as M  # noqa: E402
from app.evaluation.runner import load_gold  # noqa: E402
from app.retrieval.index import INDEX  # noqa: E402
from app.agents.router import route  # noqa: E402
from app.retrieval.expand import expand  # noqa: E402


def top6(question):
    q = expand(question)
    pool = []
    for a in route(q)["agents"]:
        pool += [dict(INDEX.rows[i], score=sc) for i, sc in INDEX.keyword_search(q, settings.top_k_bm25, [a])]
    pool.sort(key=lambda r: -r["score"])
    return pool[:6]


INDEX.load()
gold = [g for g in load_gold() if g.get("answerable", True)]
res = [M.retrieval_metrics(top6(g["question"]), g, 6) for g in gold]
urdu = [json.loads(l) for l in (ROOT / "eval" / "urdu.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
ur_hits = sum(any(p["doc_id"] in u["gold_docs"] for p in top6(u["question"])) for u in urdu)
out = {"n_english": len(gold), "hit@1": M.summarize([m["hit@1"] for m in res]), "hit@3": M.summarize([m["hit@3"] for m in res]),
       "hit@6": M.summarize([m["hit@6"] for m in res]), "mrr": M.summarize([m["mrr"] for m in res]),
       "hits@6_count": int(sum(m["hit@6"] for m in res)), "n_urdu": len(urdu), "urdu_right_document_top6": ur_hits}
(ROOT / "eval" / "experiments" / "keyword_only.json").write_text(json.dumps(out, indent=1))
print(out)
