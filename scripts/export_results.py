"""Export every evaluation result to CSV (opens in Excel), in eval/results_csv/.

  * one CSV per table of every Experiments-page entry (eval/experiments/*.json)
  * evaluation_latest_metrics.csv : the latest run of the Evaluation page (retriever + generator metrics)
  * evaluation_runs_history.csv   : every evaluation run, newest first
  * index.csv                     : what each file contains

Run with Export_Results.bat (or: python -m scripts.export_results).
"""
from __future__ import annotations

import csv
import json
import os
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "eval" / "results_csv"


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:60]


def write(name: str, columns: list, rows: list) -> None:
    with open(OUT / name, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(columns)
        w.writerows(rows)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    index = []
    import sys
    sys.path.insert(0, str(ROOT / "backend"))
    from app.evaluation.stats_page import load_experiments   # same entries as the Experiments page
    for stem, d in load_experiments(ROOT / "eval" / "experiments").items():
        for i, t in enumerate(d.get("tables", []), 1):
            name = f"{stem}__{i}_{slug(t.get('caption', 'table'))}.csv"
            write(name, t["columns"], t["rows"])
            index.append([name, d.get("title", stem), t.get("caption", "")])
    db = Path(os.environ.get("DATA_DIR") or ROOT / "data") / "startupgauge.db"
    if db.exists():
        con = sqlite3.connect(db)
        runs = con.execute("select id, created_at, trigger, n_questions, metrics from eval_runs order by created_at desc, id desc").fetchall()
        if runs:
            best = next((r for r in runs if r[3] >= 40 and json.loads(r[4] or "{}").get("generator")), runs[0])     # as on the page: the newest full run
            m = json.loads(best[4] or "{}")
            flat = []
            for part, vals in m.items():
                if isinstance(vals, dict):
                    flat += [[part, k, v] for k, v in vals.items() if not isinstance(v, (dict, list))]
                elif not isinstance(vals, list):
                    flat.append(["", part, vals])
            write("evaluation_latest_metrics.csv", ["part", "metric", "value"], flat)
            index.append(["evaluation_latest_metrics.csv", f"Evaluation page, run {best[0]} ({best[1]})", "all metrics"])
            keys = ["hit@1", "hit@3", "hit@6", "mrr", "ndcg@6", "precision@6", "routing_accuracy"]
            hist = []
            for rid, created, trig, n, mj in runs:
                r = (json.loads(mj or "{}").get("retriever") or {})
                hist.append([rid, created, trig, n] + [r.get(k) for k in keys])
            write("evaluation_runs_history.csv", ["run", "created_at", "trigger", "questions"] + keys, hist)
            index.append(["evaluation_runs_history.csv", "Evaluation page", "every run"])
    write("index.csv", ["file", "experiment", "table"], index)
    print(f"Wrote {len(index)} CSV files to {OUT}")


if __name__ == "__main__":
    main()
