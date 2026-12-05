"""Semantic vs fixed-size chunking, evaluated in English and Roman Urdu.

Each knowledge base (one built with CHUNKING=fixed, one with CHUNKING=semantic) is searched with the same
100 questions: the 50 answerable English test questions and the same 50 written in Roman Urdu
(eval/roman_urdu.jsonl). The full pipeline is used (router, hybrid search, reranker). A passage counts as
relevant when it comes from a hand-marked gold document and overlaps a gold page.

  python -m scripts.chunking_eval --label fixed      (with DATA_DIR pointing at the fixed-size knowledge base)
  python -m scripts.chunking_eval --label semantic
  python -m scripts.chunking_eval --report           (writes eval/experiments/chunking_comparison.json)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
EXP = ROOT / "eval" / "experiments"
RUNS = ROOT / "eval" / "chunking_runs"
K = 6


def load(name):
    return [json.loads(l) for l in (ROOT / "eval" / name).read_text(encoding="utf-8").splitlines() if l.strip()]


def run(label: str) -> None:
    from app.evaluation import metrics as M
    from app.evaluation.runner import routed_retrieval
    from app.retrieval.index import INDEX
    INDEX.load()
    english = [g for g in load("gold.jsonl") if g.get("answerable", True)]
    roman = load("roman_urdu.jsonl")
    rows = []
    for lang, qs in (("English", english), ("Roman Urdu", roman)):
        for g in qs:
            t = time.time()
            ps, agents = routed_retrieval(g["question"])
            ms = (time.time() - t) * 1000
            rel = [M.is_relevant(p, g) for p in ps[:K]]
            first = next((i for i, r in enumerate(rel, 1) if r), None)
            dcg = sum(1 / math.log2(i + 1) for i, r in enumerate(rel, 1) if r)
            ideal = sum(1 / math.log2(i + 1) for i in range(1, min(sum(rel) or 1, K) + 1))
            rows.append({"id": g["id"], "lang": lang, "domain": g.get("domain"),
                         "hit1": float(bool(rel and rel[0])), "hit3": float(any(rel[:3])), "hit6": float(any(rel)),
                         "mrr": 1 / first if first else 0.0, "ndcg": dcg / ideal if ideal else 0.0,
                         "prec6": sum(rel) / K, "routing": float(g.get("domain") in agents), "ms": ms})
    words = [len(r["text"].split()) for r in INDEX.rows if r.get("active") is not False]
    out = {"label": label, "passages": len(words), "avg_words": round(statistics.mean(words)),
           "median_words": int(statistics.median(words)), "rows": rows}
    (RUNS / f"chunking_{label}.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    for lang in ("English", "Roman Urdu"):
        r = [x for x in rows if x["lang"] == lang]
        print(label, lang, {k: round(sum(x[k] for x in r) / len(r), 3) for k in ("hit1", "hit6", "mrr", "ndcg", "routing")})


def report() -> None:
    res = {lab: json.loads((RUNS / f"chunking_{lab}.json").read_text(encoding="utf-8")) for lab in ("fixed", "semantic")}
    keys = [("hit1", "Hit@1"), ("hit3", "Hit@3"), ("hit6", "Hit@6"), ("mrr", "MRR"), ("ndcg", "nDCG@6"),
            ("prec6", "Precision@6"), ("routing", "Routing accuracy")]
    avg = lambda rs, k: round(sum(x[k] for x in rs) / len(rs), 3)  # noqa: E731
    table = []
    for lab, name in (("fixed", "Fixed-size (220 words, 40 overlap)"), ("semantic", "Semantic (topic breaks)")):
        for lang in ("English", "Roman Urdu", "Total"):
            rs = [x for x in res[lab]["rows"] if lang == "Total" or x["lang"] == lang]
            table.append([name, lang, len(rs)] + [avg(rs, k) for k, _ in keys] +
                         [round(statistics.median(x["ms"] for x in rs))])
    size = [["Fixed-size", res["fixed"]["passages"], res["fixed"]["avg_words"], res["fixed"]["median_words"]],
            ["Semantic", res["semantic"]["passages"], res["semantic"]["avg_words"], res["semantic"]["median_words"]]]
    agents = []
    for d in sorted({x["domain"] for x in res["semantic"]["rows"]}):
        row = [d]
        for lab in ("fixed", "semantic"):
            for lang in ("English", "Roman Urdu"):
                rs = [x for x in res[lab]["rows"] if x["domain"] == d and x["lang"] == lang]
                row.append(avg(rs, "hit6"))
        agents.append(row)
    f = {r[1]: r for r in table if r[0].startswith("Fixed")}
    s = {r[1]: r for r in table if r[0].startswith("Semantic")}
    from math import comb
    S = {(r["id"], r["lang"]): r for r in res["semantic"]["rows"]}
    mc = []
    for k, n in (("hit1", "Hit@1"), ("hit6", "Hit@6")):
        for lang in ("English", "Roman Urdu", "Total"):
            b = c = 0
            for r in res["fixed"]["rows"]:
                if lang != "Total" and r["lang"] != lang:
                    continue
                x = S[(r["id"], r["lang"])][k]
                b += r[k] > x; c += x > r[k]
            m = b + c
            p = min(1.0, 2 * sum(comb(m, i) for i in range(min(b, c) + 1)) / 2 ** m) if m else 1.0
            mc.append([n, lang, b, c, round(p, 2)])
    concl = (f"Total (100 questions): Hit@6 {f['Total'][5]} fixed vs {s['Total'][5]} semantic; MRR {f['Total'][6]} vs "
             f"{s['Total'][6]}; nDCG@6 {f['Total'][7]} vs {s['Total'][7]}. English Hit@6 {f['English'][5]} vs "
             f"{s['English'][5]}; Roman Urdu Hit@6 {f['Roman Urdu'][5]} vs {s['Roman Urdu'][5]}. "
             f"None of the differences is statistically significant (McNemar p >= {min(r[4] for r in mc)}), so on this test set neither "
             f"method is shown to be better (fixed is a few questions ahead); semantic chunking makes {res['fixed']['passages'] - res['semantic']['passages']} "
             "fewer passages, and passages end where the topic changes instead of in the middle of a sentence.")
    out = {"title": "Semantic vs fixed-size chunking (English and Roman Urdu)",
           "question": "Does cutting passages where the topic changes (semantic chunking) find the right passage more often than cutting every 220 words, in English and in Roman Urdu?",
           "method": ("The whole knowledge base was chunked twice: fixed-size (about 220 words with 40 shared) and semantic "
                      "(sentences embedded with multilingual-e5-small; a passage ends where the meaning change between "
                      "neighbouring sentences is in the top 15% for that document, between 80 and 300 words, never across a "
                      "section heading). Both were searched through the full pipeline with the 50 answerable English test "
                      "questions and the same 50 written in Roman Urdu. A passage is relevant when it comes from a gold "
                      "document and overlaps a gold page."),
           "conclusion": concl,
           "tables": [{"caption": "Retrieval results, by language and in total",
                       "columns": ["Chunking", "Language", "Questions"] + [n for _, n in keys] + ["p50 ms"], "rows": table},
                      {"caption": "Passages", "columns": ["Chunking", "Passages", "Average words", "Median words"], "rows": size},
                      {"caption": "Paired test (McNemar): questions only one method found", "columns": ["Measure", "Language", "Only fixed found it", "Only semantic found it", "p-value"], "rows": mc},
                      {"caption": "Hit@6 by agent", "columns": ["Agent", "Fixed, English", "Fixed, Roman Urdu", "Semantic, English", "Semantic, Roman Urdu"], "rows": agents}],
           "notes": ["Roman Urdu questions are the English test questions rewritten in Roman Urdu with the same gold documents and pages (eval/roman_urdu.jsonl).",
                     "Run on a 2-core machine without an LLM, so only retrieval is measured here; answer accuracy is measured separately.",
                     "p50 ms is not a fair speed comparison: the fixed-size run shared the processor with the semantic re-index."],
           "order": 3, "created_at": dt.datetime.now().isoformat(timespec="seconds")}
    (EXP / "chunking_comparison.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(concl)
    for r in table:
        print(r)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--label")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    report() if a.report else run(a.label)
