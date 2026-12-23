"""Measures the December 2026 retrieval upgrades against the earlier design, on the same questions.

    python -m scripts.advanced_rag_eval            # all sets, 5 to 10 minutes on a laptop, no internet needed
    python -m scripts.advanced_rag_eval --quick    # 40 questions of the machine-written set

Question sets
  gold        50 hand-checked questions
  roman_urdu  the same 50 in Roman Urdu
  held_out    150 machine-written questions (eval/silver.jsonl, split "test"); the settings were chosen on the other 151
  two_part    40 messages with two questions each, joined from the hand-checked set (eval/compound.jsonl)
Writes eval/experiments/advanced_rag.json for the Experiments page.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.agents import evidence  # noqa: E402
from app.agents.orchestrator import key_fact_score  # noqa: E402
from app.agents.router import route  # noqa: E402
from app.config import settings  # noqa: E402
from app.evaluation.metrics import is_relevant, retrieval_metrics  # noqa: E402
from app.retrieval.expand import expand  # noqa: E402
from app.retrieval.hybrid import retrieve  # noqa: E402
from app.retrieval.index import INDEX  # noqa: E402
from app.retrieval.multiquery import split_question  # noqa: E402
from app.retrieval.parent import full_text, with_parents  # noqa: E402
from app.store import db  # noqa: E402

EVAL = Path(settings.eval_dir)
load = lambda f: [json.loads(x) for x in (EVAL / f).read_text(encoding="utf-8").splitlines() if x.strip()]  # noqa: E731


def old(q: str) -> tuple[list[dict], list[str]]:
    """The design until December 2026: only the documents of the agents the router chose."""
    e = expand(q)
    agents = route(e)["agents"]
    ps = [p for a in agents for p in retrieve(e, [a])[0]]
    return sorted(ps, key=lambda p: -p["rerank"])[: settings.top_k_final], agents


def new(q: str) -> tuple[list[dict], list[str]]:
    e = expand(q)
    routed = route(e)["agents"]
    ps, _ = evidence.find(e, None, routed)
    return ps, list(evidence.assign(ps, routed)) or routed


def single(rows: list[dict], fn, parents: bool) -> dict:
    ms, ok, facts = [], 0, []
    for g in rows:
        ps, agents = fn(g["question"])
        ms.append(retrieval_metrics(ps, g, 6))
        ok += g["domain"] in agents
        facts.append(key_fact_score(" ".join(full_text(p) for p in (with_parents(ps) if parents else ps)), g.get("key_facts", [])))
    n = len(rows)
    return {"n": n, **{k: round(sum(m[k] for m in ms) / n, 3) for k in ("hit@1", "hit@6", "mrr")},
            "right_agent": round(ok / n, 3), "facts_in_context": round(sum(facts) / n, 3)}


def double(rows: list[dict], gold: dict, split: bool) -> dict:
    both = part = 0.0
    for r in rows:
        parts = split_question(r["question"])
        if split and len(parts) > 1:
            ps, _, _ = asyncio.run(evidence.find_parts(parts, settings.top_k_final + 2))
        else:
            ps, _ = new(r["question"]) if split else old(r["question"])
        hits = [any(is_relevant(p, gold[g]) for p in ps) for g in r["parts"]]
        both += all(hits)
        part += sum(hits) / len(hits)
    return {"n": len(rows), "both_parts_found": round(both / len(rows), 3), "a_part_found": round(part / len(rows), 3)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--only", default="", help="one set: gold, roman_urdu, held_out or two_part")
    ap.add_argument("--join", action="store_true", help="join the results of four --only runs (they can run side by side)")
    a = ap.parse_args()
    if a.join:
        parts = [EVAL / "experiments" / f"_part_{n}.json" for n in ("gold", "roman_urdu", "held_out", "two_part")]
        save({k: v for p in parts for k, v in json.loads(p.read_text(encoding="utf-8")).items()})
        for p in parts:
            p.unlink()
        return
    db.init_db()
    INDEX.load()
    gold = {g["id"]: g for g in load("gold.jsonl")}
    sets = {"gold": [g for g in gold.values() if g.get("answerable", True)], "roman_urdu": load("roman_urdu.jsonl"),
            "held_out": [g for g in load("silver.jsonl") if g["split"] == "test"]}
    if a.quick:
        sets = {"held_out": sets["held_out"][::4]}
    out = {}
    for name, rows in sets.items():
        if a.only and a.only != name:
            continue
        out[name] = {"before": single(rows, old, False), "after": single(rows, new, True)}
        print(name, json.dumps(out[name]), flush=True)
    if not a.quick and a.only in ("", "two_part"):
        rows = load("compound.jsonl")
        out["two_part"] = {"before": double(rows, gold, False), "after": double(rows, gold, True)}
        print("two_part", json.dumps(out["two_part"]), flush=True)
    if a.only:
        (EVAL / "experiments" / f"_part_{a.only}.json").write_text(json.dumps(out), encoding="utf-8")
    elif not a.quick:
        save(out)


def save(out: dict) -> None:
    label = {"gold": "Hand-checked questions", "roman_urdu": "Same questions in Roman Urdu", "held_out": "Machine-written, held out"}
    f = lambda v: f"{v:.2f}"  # noqa: E731
    rows = [[label[k], str(v["before"]["n"]), *(f"{f(v['before'][m])} to {f(v['after'][m])}" for m in
             ("hit@1", "hit@6", "mrr", "right_agent", "facts_in_context"))] for k, v in out.items() if k in label]
    two, held = out["two_part"], out["held_out"]
    data = {
        "order": 0, "created_at": db.now(),
        "title": "Evidence-led search, two-part questions and parent context (December 2026)",
        "question": "Does searching all documents, with the router only nudging, find more than letting the router decide?",
        "method": "Same questions, same index and models, no AI. Before = the router's agents only. After = all documents with a small "
                 "bonus for the router's agents, plus the text around the two best passages. The bonus was chosen on 151 "
                 "machine-written questions; the held-out 150 were not used for tuning.",
        "tables": [
            {"caption": "One question per message (before to after)",
             "columns": ["Question set", "Questions", "Right passage first", "Right passage in top 6", "MRR", "Right agent",
                         "Key facts in context"], "rows": rows},
            {"caption": "Two questions in one message", "columns": ["Design", "Messages", "Evidence for both parts", "Evidence for a part"],
             "rows": [[k, two[w]["n"], two[w]["both_parts_found"], two[w]["a_part_found"]] for k, w in (("Before", "before"), ("After", "after"))]}],
        "conclusion": f"On the held-out questions the right passage is in the top 6 for {f(held['after']['hit@6'])} instead of "
                      f"{f(held['before']['hit@6'])}. For messages with two questions, evidence for BOTH parts is found in "
                      f"{two['after']['both_parts_found']:.0%} instead of {two['before']['both_parts_found']:.0%} (40 messages). The machine-written questions "
                      "were each made from one passage and have not been reviewed by a person.",
        "raw": out,
    }
    path = EVAL / "experiments" / "advanced_rag.json"
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    print("saved", path)


if __name__ == "__main__":
    main()
