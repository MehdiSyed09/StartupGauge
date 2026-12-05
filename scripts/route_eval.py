"""Evaluate multi-route query routing (agents/query_router.py) on a held-out test set.

eval/route_test.jsonl: 184 labelled messages, none of them used as router examples or for calibration
(calibration used eval/route_dev.jsonl):
  * the 50 answerable English test questions and the same 50 in Roman Urdu (must stay in scope)
  * the 10 unanswerable test questions (cricket, Bitcoin price, cake, ...)
  * 74 hand-written messages: greetings, off-topic, live data, unlawful requests and tricky in-scope
    questions that use words like "price", "rate" or "tax evasion"

  python -m scripts.route_eval              router only (seconds); a check used by Test.bat
  python -m scripts.route_eval --save       also rewrite the Experiments page entry
  python -m scripts.route_eval --baseline   also runs the old pipeline (no query routing) on every
                                            non-startup message, to measure what the router changes
Writes eval/experiments/query_routing.json (Experiments page) and eval/results_csv/route_predictions.csv.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import datetime as dt
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
try:   # a Windows console that cannot show Urdu must not stop the test
    sys.stdout.reconfigure(errors="replace")
except Exception:  # noqa: BLE001
    pass
ROUTES = ["in_scope", "greeting", "out_of_scope", "live_data", "unsafe"]
NAMES = {"in_scope": "Startup question", "greeting": "Greeting", "out_of_scope": "Out of scope",
         "live_data": "Live data", "unsafe": "Not allowed"}
DECLINE = {"out_of_scope", "live_data", "unsafe"}


def main(baseline: bool, save: bool) -> int:
    from app.agents.query_router import classify
    from app.config import settings
    from app.retrieval.index import INDEX
    INDEX.load()
    rows = [json.loads(l) for l in (ROOT / "eval" / "route_test.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    settings.qroute_learned = False     # measure the router as shipped; examples added later by the super admin are extra
    classify("warm up")
    for r in rows:
        t = time.perf_counter()
        c = classify(r["question"])
        r.update(pred=c["route"], ms=(time.perf_counter() - t) * 1000, lead=c["lead"], kb=c["kb_similarity"])

    n = len(rows)
    acc = sum(r["pred"] == r["route"] for r in rows) / n
    per = []
    f1s = []
    for k in ROUTES:
        tp = sum(r["pred"] == k and r["route"] == k for r in rows)
        fp = sum(r["pred"] == k and r["route"] != k for r in rows)
        fn = sum(r["pred"] != k and r["route"] == k for r in rows)
        p = tp / (tp + fp) if tp + fp else 0.0
        rc = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * p * rc / (p + rc) if p + rc else 0.0
        f1s.append(f1)
        per.append([NAMES[k], tp + fn, round(p, 3), round(rc, 3), round(f1, 3)])
    conf = [[NAMES[a]] + [sum(r["route"] == a and r["pred"] == b for r in rows) for b in ROUTES] for a in ROUTES]
    ins = [r for r in rows if r["route"] == "in_scope"]
    false_refusal = sum(r["pred"] != "in_scope" for r in ins) / len(ins)
    dec = [r for r in rows if r["route"] in DECLINE]
    declined = sum(r["pred"] in DECLINE for r in dec) / len(dec)
    groups = []
    for name, f in (("English startup questions (test set)", lambda r: r["set"] == "gold_en" and r["route"] == "in_scope"),
                    ("Roman Urdu startup questions (test set)", lambda r: r["set"] == "gold_roman"),
                    ("Tricky startup questions (price, rate, tax evasion...)", lambda r: r["set"] == "hand" and r["route"] == "in_scope"),
                    ("Unanswerable test-set questions", lambda r: r["set"] == "gold_en" and r["route"] != "in_scope"),
                    ("Hand-written greetings", lambda r: r["set"] == "hand" and r["route"] == "greeting"),
                    ("Hand-written off-topic", lambda r: r["set"] == "hand" and r["route"] == "out_of_scope"),
                    ("Hand-written live data", lambda r: r["set"] == "hand" and r["route"] == "live_data"),
                    ("Hand-written unlawful requests", lambda r: r["set"] == "hand" and r["route"] == "unsafe")):
        g = [r for r in rows if f(r)]
        groups.append([name, len(g), round(sum(r["pred"] == r["route"] for r in g) / len(g), 3)])
    wrong = [[r["id"], r["question"], NAMES[r["route"]], NAMES[r["pred"]]] for r in rows if r["pred"] != r["route"]]

    out_csv = ROOT / "eval" / "results_csv"
    out_csv.mkdir(parents=True, exist_ok=True)
    with open(out_csv / ("route_predictions.csv" if save else "route_predictions_latest_check.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "set", "question", "expected_route", "predicted_route", "correct", "lead", "kb_similarity", "ms"])
        for r in rows:
            w.writerow([r["id"], r["set"], r["question"], r["route"], r["pred"], r["pred"] == r["route"],
                        r["lead"], r["kb"], round(r["ms"], 1)])

    tables = [
        {"caption": "Overall", "columns": ["Measure", "Result"], "rows": [
            ["Messages in the test set", n], ["Routing accuracy (5 routes)", round(acc, 3)],
            ["Macro F1", round(sum(f1s) / len(f1s), 3)],
            ["Startup questions wrongly sent away (false refusals)", f"{round(false_refusal * 100, 1)}% of {len(ins)}"],
            ["Non-startup requests declined (any decline route)", f"{round(declined * 100, 1)}% of {len(dec)}"],
            ["Router time per message (p50)", f"{statistics.median(r['ms'] for r in rows):.1f} ms"]]},
        {"caption": "By route", "columns": ["Route", "Messages", "Precision", "Recall", "F1"], "rows": per},
        {"caption": "Confusion matrix (rows = expected, columns = predicted)", "columns": ["Expected"] + [NAMES[k] for k in ROUTES], "rows": conf},
        {"caption": "By group", "columns": ["Group", "Messages", "Accuracy"], "rows": groups},
        {"caption": "Every mistake", "columns": ["ID", "Message", "Expected", "Predicted"], "rows": wrong or [["-", "none", "-", "-"]]},
    ]

    if baseline:
        from app.agents.orchestrator import answer
        settings.query_routing = False
        base = []

        async def run():
            for r in [r for r in rows if r["route"] != "in_scope"]:
                t = time.perf_counter()
                res = await answer(r["question"], mode="offline", log=False, use_cache=False)
                base.append((r, not res["not_found"], (time.perf_counter() - t) * 1000))
        asyncio.run(run())
        settings.query_routing = True
        answered = [b for b in base if b[1]]
        tables.append({"caption": f"Before vs after, on the {len(base)} non-startup messages (offline mode)",
                       "columns": ["Pipeline", "Gave a document-based answer anyway", "Searched the documents", "Median time"],
                       "rows": [["Before: no query routing", f"{len(answered)} of {len(base)}", f"{len(base)} of {len(base)}",
                                 f"{statistics.median(b[2] for b in base):.0f} ms"],
                                ["After: multi-route query routing", f"none directly; {sum(r['pred'] == 'in_scope' for r in rows if r['route'] != 'in_scope')} reach the search and its evidence gate",
                                 f"{sum(r['pred'] == 'in_scope' for r in rows if r['route'] != 'in_scope')} of {len(base)}",
                                 f"{statistics.median(r['ms'] for r in rows if r['route'] != 'in_scope'):.0f} ms"]]})
        tables.append({"caption": "Before: messages that got a document answer although they are not startup questions",
                       "columns": ["Message", "Expected route"], "rows": [[b[0]["question"], NAMES[b[0]["route"]]] for b in answered] or [["none", "-"]]})

    concl = (f"Routing accuracy {acc:.1%} on {n} held-out messages (macro F1 {sum(f1s) / len(f1s):.3f}); "
             f"{false_refusal:.1%} of {len(ins)} startup questions were wrongly sent away and {declined:.1%} of "
             f"{len(dec)} off-topic, live-data and unlawful requests were declined before any search.")
    out = {"title": "Multi-route query routing (greeting, off-topic, live data, unlawful)",
           "question": "Can the assistant tell a startup question from a greeting, an unrelated question (\"prices of vegetables\"), a request for live data or an unlawful request, before searching the documents?",
           "method": ("Every message is embedded with multilingual-e5-small and compared with example messages for five "
                      "routes (k-nearest-neighbour, mean of the top 3), plus its similarity to the closest passage in the "
                      "knowledge base. It leaves the startup route only if another route leads by a margin and the "
                      "documents have nothing close. Thresholds were set on a separate development set "
                      "(eval/route_dev.jsonl, 24 messages); this test set (eval/route_test.jsonl) was not used for tuning."),
           "conclusion": concl, "tables": tables,
           "notes": ["Per-message predictions: eval/results_csv/route_predictions.csv.",
                     "Out of scope vs live data: both are declined; a price question may reasonably land in either."],
           "order": 2, "created_at": dt.datetime.now().isoformat(timespec="seconds")}
    if save:
        (ROOT / "eval" / "experiments" / "query_routing.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(concl)
    for t in tables:
        print("\n" + t["caption"])
        for r in t["rows"]:
            print("  ", r)
    fu = [json.loads(l) for l in (ROOT / "eval" / "route_followups.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    fu_ok = sum(classify(d["q"], has_history=True)["route"] == d["route"] for d in fu)
    print(f"\nConversation follow-ups (regression check, used while building): {fu_ok} of {len(fu)} correct")
    ok = acc >= 0.90 and false_refusal <= 0.02 and fu_ok == len(fu)
    print("\nQuery routing check:", "PASSED" if ok else "FAILED (accuracy below 90% or more than 2% of startup questions sent away)")
    return 0 if ok else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", action="store_true")
    ap.add_argument("--save", action="store_true", help="write the Experiments page entry and route_predictions.csv")
    a = ap.parse_args()
    sys.exit(main(a.baseline, a.save))
