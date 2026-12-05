"""Hybrid (meaning + keywords) vs semantic-only (meaning) search, in English and Roman Urdu.

  SEARCH_MODE=hybrid   python -m scripts.chunking_eval --label search_hybrid
  SEARCH_MODE=semantic python -m scripts.chunking_eval --label search_semantic
  python -m scripts.search_mode_eval          (writes eval/experiments/search_mode_comparison.json)
"""
from __future__ import annotations

import datetime as dt
import json
import statistics
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS, EXP = ROOT / "eval" / "chunking_runs", ROOT / "eval" / "experiments"
KEYS = [("hit1", "Hit@1"), ("hit3", "Hit@3"), ("hit6", "Hit@6"), ("mrr", "MRR"), ("ndcg", "nDCG@6"),
        ("prec6", "Precision@6"), ("routing", "Routing accuracy")]


def main() -> None:
    res = {m: json.loads((RUNS / f"chunking_search_{m}.json").read_text(encoding="utf-8"))["rows"] for m in ("hybrid", "semantic")}
    avg = lambda rs, k: round(sum(x[k] for x in rs) / len(rs), 3)  # noqa: E731
    table = []
    for m, name in (("hybrid", "Hybrid"), ("semantic", "Semantic")):
        for lang in ("English", "Roman Urdu", "Total"):
            rs = [x for x in res[m] if lang == "Total" or x["lang"] == lang]
            table.append([name, lang, len(rs)] + [avg(rs, k) for k, _ in KEYS] + [round(statistics.median(x["ms"] for x in rs))])
    S = {(r["id"], r["lang"]): r for r in res["semantic"]}
    mc = []
    for k, n in (("hit1", "Hit@1"), ("hit6", "Hit@6")):
        for lang in ("English", "Roman Urdu", "Total"):
            b = c = 0
            for r in res["hybrid"]:
                if lang != "Total" and r["lang"] != lang:
                    continue
                x = S[(r["id"], r["lang"])][k]
                b += r[k] > x
                c += x > r[k]
            m = b + c
            p = min(1.0, 2 * sum(comb(m, i) for i in range(min(b, c) + 1)) / 2 ** m) if m else 1.0
            mc.append([n, lang, b, c, round(p, 2)])
    h = {r[1]: r for r in table if r[0].startswith("Hybrid")}
    s = {r[1]: r for r in table if r[0].startswith("Semantic")}
    sig = [r for r in mc if r[4] < 0.05]
    concl = (f"Total Hit@6: hybrid {h['Total'][5]} vs semantic {s['Total'][5]}; MRR {h['Total'][6]} vs {s['Total'][6]}. "
             f"English Hit@6 {h['English'][5]} vs {s['English'][5]}; Roman Urdu Hit@6 {h['Roman Urdu'][5]} vs {s['Roman Urdu'][5]}. "
             + ("Significant differences (McNemar p < 0.05): " + "; ".join(f"{r[0]} {r[1]} p={r[4]}" for r in sig) + "."
                if sig else f"No difference is statistically significant (McNemar p >= {min(r[4] for r in mc)})."))
    out = {"title": "Semantic-only vs hybrid search (English and Roman Urdu)",
           "question": "Does searching by meaning alone find the right passage as well as meaning plus keywords?",
           "method": ("The same knowledge base (semantic chunks) was searched two ways through the full pipeline (router, "
                      "search, cross-encoder reranker): hybrid = embeddings + BM25 keywords merged with RRF; semantic = "
                      "embeddings only, with no keyword index in search or routing. 100 questions: 50 English test "
                      "questions and the same 50 in Roman Urdu. A passage is relevant when it comes from a gold "
                      "document and overlaps a gold page."),
           "conclusion": concl,
           "tables": [{"caption": "Retrieval results, by language and in total",
                       "columns": ["Search", "Language", "Questions"] + [n for _, n in KEYS] + ["p50 ms"], "rows": table},
                      {"caption": "Paired test (McNemar): questions only one method found",
                       "columns": ["Measure", "Language", "Only hybrid found it", "Only semantic found it", "p-value"], "rows": mc}],
           "notes": ["Switch with SEARCH_MODE=semantic or SEARCH_MODE=hybrid in .env (default shown on the System page)."],
           "order": 4, "created_at": dt.datetime.now().isoformat(timespec="seconds")}
    (EXP / "search_mode_comparison.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(concl)
    for r in table:
        print(r)
    for r in mc:
        print(r)


if __name__ == "__main__":
    main()
