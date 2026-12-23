"""Do everyday words find the right law? 40 questions the way a founder would say them (eval/founder_voice.jsonl).

    python -m scripts.founder_voice_eval            # half "dev" (used to improve the word list) and half "test" (never used)
    python -m scripts.founder_voice_eval --show     # also lists the misses

Compares the search with and without the list of everyday words in retrieval/expand.py. No internet needed.
A hit: a passage of a right document is among the 6. Strong: it is, and the evidence is good enough to answer from.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.agents import evidence  # noqa: E402
from app.agents.router import route  # noqa: E402
from app.config import settings  # noqa: E402
from app.retrieval import expand as words  # noqa: E402
from app.retrieval.index import INDEX  # noqa: E402
from app.store import db  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", action="store_true")
    show = ap.parse_args().show
    db.init_db()
    INDEX.load()
    rows = [json.loads(x) for x in (Path(settings.eval_dir) / "founder_voice.jsonl").read_text(encoding="utf-8").splitlines()]
    table = list(words._EVERYDAY)
    out = {}
    for name, use in (("without the word list", []), ("with the word list", table)):
        words._EVERYDAY[:] = use
        for g in rows:
            q = words.expand(g["question"])
            found, _ = evidence.find(q, None, route(q)["agents"])
            right = [p["rerank"] for p in found if p["doc_id"] in g["gold_docs"]]
            r = out.setdefault((name, g["split"]), {"n": 0, "first": 0, "hit": 0, "strong": 0})
            r["n"] += 1
            r["first"] += bool(found) and found[0]["doc_id"] in g["gold_docs"]
            r["hit"] += bool(right)
            strong = bool(right) and max(right) >= settings.abstain_rerank_logit
            r["strong"] += strong
            if show and use and not strong:
                print(f"  {g['split']} {g['id']} {g['question']}\n       {[(p['doc_id'], p['section'][:30], round(p['rerank'], 1)) for p in found[:3]]}")
    words._EVERYDAY[:] = table
    for (name, split), r in out.items():
        print(f"{name:24} {split:5} n={r['n']}  right law first {r['first'] / r['n']:.2f}  in the 6 {r['hit'] / r['n']:.2f}  strong {r['strong'] / r['n']:.2f}")


if __name__ == "__main__":
    main()
