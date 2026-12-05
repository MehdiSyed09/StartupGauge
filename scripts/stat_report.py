"""Statistics for the evaluation: precision, recall, F1 and accuracy with 95% ranges (bootstrap).

Ground truth = eval/gold.jsonl: 50 questions with a reference answer and key facts, 10 out-of-scope questions.
A system answer is CORRECT when it contains every key fact of the reference answer.
  precision = correct answers / answers given          recall = correct answers / questions that have an answer
  F1 = 2PR / (P + R)                                    accuracy = (correct answers + correct refusals) / all questions
The 95% range is a percentile bootstrap: the questions are re-sampled 10,000 times with replacement (seed 7).
Input: eval/experiments/stat_eval_rows.jsonl (scripts/stat_eval.py) + stat_eval_oos.jsonl. Output: statistics.json"""
from __future__ import annotations
import json, math, random, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.agents.orchestrator import key_fact_score  # noqa: E402
EXP = ROOT / "eval" / "experiments"
B, SEED = 10000, 7


def rows(name):
    p = EXP / name
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []


def prf(items):
    """items: (answerable, answered, correct)."""
    correct = sum(1 for a, ans, c in items if a and ans and c)
    answered = sum(1 for a, ans, c in items if ans)
    answerable = sum(1 for a, ans, c in items if a)
    right_refusal = sum(1 for a, ans, c in items if not a and not ans)
    p = correct / answered if answered else 0.0
    r = correct / answerable if answerable else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": p, "recall": r, "f1": f, "accuracy": (correct + right_refusal) / len(items)}


def boot(items, fn):
    rnd = random.Random(SEED)
    point = fn(items)
    sims = {k: [] for k in point}
    for _ in range(B):
        s = fn([items[rnd.randrange(len(items))] for _ in items])
        for k in point:
            sims[k].append(s[k])
    out = {}
    for k, v in point.items():
        xs = sorted(sims[k])
        out[k] = {"value": round(v, 3), "low": round(xs[int(0.025 * B)], 3), "high": round(xs[int(0.975 * B) - 1], 3)}
    return out


def wilson(k, n, z=1.96):
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return {"value": round(p, 3), "low": round(c - h, 3), "high": round(min(1.0, c + h), 3), "k": k, "n": n}


def toks(t):
    return re.findall(r"[a-z0-9]+", re.sub(r"\[\d+\]", " ", t.lower()))


def token_prf(ans, ref):
    a, r = toks(ans), toks(ref)
    if not a or not r:
        return 0.0, 0.0, 0.0
    common = sum(min(a.count(w), r.count(w)) for w in set(a))
    if not common:
        return 0.0, 0.0, 0.0
    p, rc = common / len(a), common / len(r)
    return p, rc, 2 * p * rc / (p + rc)


def refused(text):
    t = text.lower()
    return any(w in t for w in ("not found", "no information", "cannot find", "do not have", "don't have", "not in the documents",
                                "outside", "unable to", "cannot answer", "can't answer", "not covered", "not related"))


def main():
    ans, oos = rows("stat_eval_rows.jsonl"), rows("stat_eval_oos.jsonl")
    mem_by = {m["id"]: m["answer_memory"] for m in rows("stat_eval_memory.jsonl")}
    for g in ans:
        g["answer_memory"] = mem_by[g["id"]]
    rag, mem = [], []
    for g in ans:
        rag.append((True, not g["not_found"], key_fact_score(g["answer_rag"], g["key_facts"]) == 1.0))
        mem.append((True, True, key_fact_score(g["answer_memory"], g["key_facts"]) == 1.0))
    for g in oos:
        rag.append((False, not g["refused_rag"], False))
        mem.append((False, not refused(g["answer_memory"]), False))
    out = {"questions": {"answerable": len(ans), "out_of_scope": len(oos)}, "model": ans[0]["model"] if ans else None,
           "with_documents": boot(rag, prf), "from_memory": boot(mem, prf)}
    kf = lambda key: (lambda it: {"key_facts": sum(key_fact_score(g[key], g["key_facts"]) for g in it) / len(it)})
    out["key_fact_share"] = {"with_documents": boot(ans, kf("answer_rag"))["key_facts"], "from_memory": boot(ans, kf("answer_memory"))["key_facts"]}
    diff = lambda it: {"gain": sum(key_fact_score(g["answer_rag"], g["key_facts"]) - key_fact_score(g["answer_memory"], g["key_facts"]) for g in it) / len(it)}
    out["key_fact_gain_paired"] = boot(ans, diff)["gain"]
    tp = lambda it: dict(zip(("token_precision", "token_recall", "token_f1"),
                             [sum(x) / len(it) for x in zip(*[token_prf(g["answer_rag"], g["reference"]) for g in it])]))
    out["token_overlap_with_reference"] = boot(ans, tp)
    out["counts"] = {"with_documents": {"correct": sum(c and a for _, a, c in rag), "answered": sum(a for _, a, _ in rag)},
                     "from_memory": {"correct": sum(c and a for _, a, c in mem), "answered": sum(a for _, a, _ in mem)}}
    # retrieval, from the recorded runs
    rep = json.loads(sorted((ROOT / "eval" / "reports").glob("eval_*.json"))[-1].read_text(encoding="utf-8"))
    ar = [r for r in rep["rows"] if r["answerable"]]
    un = [r for r in rep["rows"] if not r["answerable"]]
    out["retrieval"] = {"hit@1": wilson(int(sum(r["hit@1"] for r in ar)), len(ar)), "hit@6": wilson(int(sum(r["hit@6"] for r in ar)), len(ar)),
                        "routing": wilson(int(sum(r["routing_correct"] for r in ar)), len(ar)),
                        "out_of_scope_refused_by_gate": wilson(sum(1 for r in un if r["abstained"]), len(un))}
    (EXP / "statistics.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
