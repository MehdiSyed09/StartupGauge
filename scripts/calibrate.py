"""Calibrate the evidence threshold (the fix for "the similarity problem").

For every test question it records the best reranker score the routed agents found.
In-scope questions should score high, out-of-scope ones low. The script picks the
threshold that separates them best and shows how many of each would be answered.

    python -m scripts.calibrate            # report only
    python -m scripts.calibrate --write    # also save ABSTAIN_RERANK_LOGIT to .env

Re-run it after adding a batch of documents: more documents = more near-misses.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.agents.router import route  # noqa: E402
from app.evaluation.runner import load_gold  # noqa: E402
from app.retrieval import models  # noqa: E402
from app.retrieval.hybrid import retrieve  # noqa: E402
from app.retrieval.index import INDEX  # noqa: E402
from app.store import db  # noqa: E402


def best_score(q: str) -> float:
    best = -99.0
    for a in route(q)["agents"]:
        ps, _ = retrieve(q, [a])
        if ps:
            best = max(best, ps[0]["rerank"])
    return best


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    db.init_db()
    INDEX.load()
    models.embedder()
    models.reranker()
    gold = load_gold()
    pos, neg = [], []
    for g in gold:
        s = best_score(g["question"])
        (pos if g.get("answerable", True) else neg).append((s, g["id"], g["question"]))
        print(f"{g['id']:>5}  {'in ' if g.get('answerable', True) else 'OUT'}  best={s:6.2f}  {g['question'][:70]}")
    cands = sorted({round(s, 2) for s, *_ in pos + neg})
    best_t, best_acc = None, -1.0
    for t in [c - 0.01 for c in cands] + [c + 0.01 for c in cands]:
        tp = sum(s >= t for s, *_ in pos)
        tn = sum(s < t for s, *_ in neg)
        # balanced accuracy: in-scope answered and out-of-scope refused count equally
        acc = 0.5 * tp / max(1, len(pos)) + 0.5 * tn / max(1, len(neg))
        if acc > best_acc or (acc == best_acc and best_t is not None and abs(t + 4) < abs(best_t + 4)):
            best_t, best_acc = t, acc
    lowest_in = min(pos)[0] if pos else None
    highest_out = max(neg)[0] if neg else None
    print(f"\nIn-scope best scores:     min {lowest_in:.2f}")
    print(f"Out-of-scope best scores: max {highest_out:.2f}")
    print(f"Suggested ABSTAIN_RERANK_LOGIT = {best_t:.2f}  (balanced accuracy {best_acc:.0%})")
    if args.write:
        env = ROOT / ".env"
        lines = [l for l in (env.read_text(encoding="utf-8").splitlines() if env.exists() else []) if not l.startswith("ABSTAIN_RERANK_LOGIT=")]
        lines.append(f"ABSTAIN_RERANK_LOGIT={best_t:.2f}")
        env.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"Written to {env}. Restart the server to use it.")
