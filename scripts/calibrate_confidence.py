"""Teaches the confidence score what a search result is really worth.

    python -m scripts.calibrate_confidence            # about 15 minutes, no internet needed
    python -m scripts.calibrate_confidence --part 0/4  # one of four parts at the same time, then --fit

Each machine-written question (eval/silver.jsonl) is searched twice:
  1. normally. Right when one of the 6 passages is on the page the question was written from.
  2. with that document hidden, as if it were not in the library. Whatever comes back is a near miss.
A small logistic model learns from the 151 training questions to tell 1 from 2 by the search scores. It is judged on
the 150 other questions: when it says 80%, the passage should be right about 80% of the time.
Writes eval/calibration.json, which the app reads. A hidden document's question may still be answered by another
document, and is counted as wrong here, so the score leans to the careful side.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.agents import evidence  # noqa: E402
from app.agents.result import FEATURES, features  # noqa: E402
from app.agents.router import route  # noqa: E402
from app.config import settings  # noqa: E402
from app.evaluation.metrics import is_relevant  # noqa: E402
from app.retrieval.expand import expand  # noqa: E402
from app.retrieval.index import INDEX, CorpusIndex  # noqa: E402
from app.store import db  # noqa: E402

EVAL = Path(settings.eval_dir)
OUT = EVAL / "calibration.json"


def hide(docs: set[str]) -> None:
    """The search behaves as if these documents were not in the library."""
    for name in ("dense_search", "keyword_search"):
        real = getattr(CorpusIndex, name)
        if not docs:
            INDEX.__dict__.pop(name, None)
            continue

        def search(q, k, domains=None, real=real):
            return [(i, s) for i, s in real(INDEX, q, k * 4, domains) if INDEX.rows[i]["doc_id"] not in docs][:k]
        setattr(INDEX, name, search)


def collect(rows: list[dict]) -> list[dict]:
    out = []
    for g in rows:
        q = expand(g["question"])
        for hidden in (False, True):
            hide(set(g["gold_docs"]) if hidden else set())
            found, _ = evidence.find(q, None, route(q)["agents"])
            out.append({"id": g["id"], "split": g["split"], "hidden": hidden, "x": features(found),
                        "y": int(not hidden and any(is_relevant(p, g) for p in found))})
    hide(set())
    return out


def fit(x: np.ndarray, y: np.ndarray, l2: float = 1.0) -> np.ndarray:
    """Logistic regression by Newton's method. The last weight is the constant."""
    x = np.c_[x, np.ones(len(x))]
    w = np.zeros(x.shape[1])
    keep = np.r_[np.full(x.shape[1] - 1, l2), 0.0]
    for _ in range(50):
        p = 1 / (1 + np.exp(-x @ w))
        step = np.linalg.solve((x * (p * (1 - p))[:, None]).T @ x + np.diag(keep + 1e-9), x.T @ (p - y) + keep * w)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return w


def judge(p: np.ndarray, y: np.ndarray, bins: int = 10) -> dict:
    """Brier score and expected calibration error (both: lower is better), and how well right and wrong are kept apart."""
    which = np.minimum((p * bins).astype(int), bins - 1)
    ece = sum(abs(p[which == b].mean() - y[which == b].mean()) * (which == b).mean() for b in range(bins) if (which == b).any())
    pos, neg = p[y == 1], p[y == 0]
    auc = float(((pos[:, None] > neg).mean() + 0.5 * (pos[:, None] == neg).mean()))
    return {"brier": round(float(((p - y) ** 2).mean()), 4), "calibration_error": round(float(ece), 4), "auc": round(auc, 4)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", help="for example 0/4")
    ap.add_argument("--fit", action="store_true", help="only fit, from the parts collected before")
    a = ap.parse_args()
    tmp = Path(settings.data_dir) / "calibration_parts"
    tmp.mkdir(exist_ok=True)
    if a.part:                     # several at the same time: one thread each, or they fight over the processor
        os.cpu_count = lambda: 1
    if not a.fit:
        db.init_db()
        INDEX.load()
        k, n = map(int, (a.part or "0/1").split("/"))
        rows = [json.loads(line) for line in (EVAL / "silver.jsonl").read_text(encoding="utf-8").splitlines()][k::n]
        (tmp / f"{k}_{n}.json").write_text(json.dumps(collect(rows)))
        if a.part:
            return
    data = [r for f in sorted(tmp.glob("*.json")) for r in json.loads(f.read_text())]
    x, y = np.array([r["x"] for r in data]), np.array([r["y"] for r in data])
    train = np.array([r["split"] == "train" for r in data])
    mean, std = x[train].mean(0), x[train].std(0) + 1e-9
    z = (x - mean) / std
    w = fit(z[train], y[train])
    p = 1 / (1 + np.exp(-(np.c_[z, np.ones(len(z))] @ w)))
    before = 1 / (1 + np.exp(-x[:, 0] / 2))
    test = ~train
    report = {"features": FEATURES, "mean": mean.round(5).tolist(), "std": std.round(5).tolist(), "weights": w.round(5).tolist(),
              "trained_on": int(train.sum()), "tested_on": int(test.sum()),
              "held_out": judge(p[test], y[test]), "hand_made_formula_before": judge(before[test], y[test])}
    OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    for f in tmp.glob("*.json"):
        f.unlink()
    tmp.rmdir()


if __name__ == "__main__":
    main()
