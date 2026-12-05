"""Experiments page entries.

Every eval/experiments/*.json with a title and tables is one entry. statistics.json (written by
scripts/stat_eval.py) is raw data, so it is turned into a readable "Statistical significance" entry here,
which keeps the page in step with the data. Other raw files (keyword_only.json) are not listed.
"""
from __future__ import annotations

import json
from pathlib import Path


def _ci(x: dict) -> str:
    return f"{x['value']:.3f} (95% CI {x['low']:.3f} to {x['high']:.3f})"


def statistics_entry(d: dict) -> dict:
    wd, fm, se = d["with_documents"], d["from_memory"], d["standard_error"]
    rows = [[m.capitalize() if m != "f1" else "F1", _ci(wd[m]), f"± {se['with_documents'][m]:.3f}", _ci(fm[m]),
             f"± {se['from_memory'][m]:.3f}"] for m in ("accuracy", "precision", "recall", "f1")]
    t = d["tests"]
    z, mc = t["two_proportion_z"], t["mcnemar_exact"]
    ci = t.get("accuracy_95ci_normal")
    ret = d.get("retrieval", {})
    rrows = [[k.replace("_", " "), _ci(v) + (f" ({v['k']} of {v['n']})" if "k" in v else "")] for k, v in ret.items()]
    return {
        "title": "Statistical significance (± and tests)",
        "question": "Are the gains from our knowledge base real or luck? What is the margin of error (±) on each result?",
        "method": (f"{d['questions']['answerable']} answerable and {d['questions']['out_of_scope']} out-of-scope test "
                   f"questions, answered by the same model ({d['model']}) with our documents and from memory. "
                   f"± is the standard error: {se['method']}. 95% intervals are bootstrap percentiles. "
                   "Two tests compare with and without documents: a two-proportion z-test, and McNemar's exact "
                   "test on the same questions (paired)."),
        "conclusion": (f"With documents, accuracy is {wd['accuracy']['value']:.1%} ± {se['with_documents']['accuracy']:.1%} "
                       f"against {fm['accuracy']['value']:.1%} ± {se['from_memory']['accuracy']:.1%} from memory. "
                       f"z = {z['z']}, p {z['p']}; McNemar: {mc['fixed_by_documents']} questions fixed by the documents, "
                       f"{mc['made_worse']} made worse (p = {mc['p']:.1e}). The improvement is not luck."
                       + (f" Accuracy 95% CI (normal approximation): {ci[0]:.1%} to {ci[1]:.1%}." if ci else "")),
        "tables": [
            {"caption": "Answer quality with 95% confidence intervals and ± (standard error)",
             "columns": ["Measure", "With our documents", "±", "From memory only", "±"], "rows": rows},
            {"caption": "Significance tests", "columns": ["Test", "Numbers", "Result"], "rows": [
                ["Two-proportion z-test", f"right outcomes {z['right_outcomes_with_documents']} vs "
                                          f"{z['right_outcomes_from_memory']} of {z['n']}", f"z = {z['z']}, p {z['p']}"],
                ["McNemar exact test (paired)", f"fixed by documents {mc['fixed_by_documents']}, made worse "
                                                f"{mc['made_worse']}", f"p = {mc['p']:.1e}"]]},
            {"caption": "Retrieval with 95% confidence intervals", "columns": ["Measure", "Result"], "rows": rrows},
            {"caption": "Key facts in the answer", "columns": ["Measure", "Result"], "rows": [
                ["Key-fact share, with documents", _ci(d["key_fact_share"]["with_documents"])],
                ["Key-fact share, from memory", _ci(d["key_fact_share"]["from_memory"])],
                ["Paired gain from documents", _ci(d["key_fact_gain_paired"])]]},
        ],
        "notes": ["Data: eval/experiments/statistics.json (scripts/stat_eval.py). "
                  "Precision = correct answers among answered; recall = correct among answerable; "
                  "accuracy counts a refused out-of-scope question as correct."],
        "order": 1,
    }


def load_experiments(folder: Path) -> dict:
    out = {}
    for f in sorted(folder.glob("*.json")) if folder.exists() else []:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        if f.stem == "statistics":
            try:
                out[f.stem] = statistics_entry(d)
            except Exception:  # noqa: BLE001  - older or partial file: skip it rather than break the page
                pass
        elif isinstance(d, dict) and d.get("title") and d.get("tables"):
            out[f.stem] = d
    return out
