"""Runs the test set through the full pipeline and stores the scores.

    python -m scripts.run_eval                  # all questions
    python -m scripts.run_eval --limit 10       # quick check
    python -m scripts.run_eval --retrieval-only # no AI calls, ~1 minute, works offline

Runs automatically every week (see scheduler.py) and on demand from the Evaluation page.
"""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import numpy as np
from sqlalchemy import insert, select

from ..agents import orchestrator
from ..agents.router import route
from ..config import settings
from ..llm import prompts
from ..llm.providers import CHAIN, parse_json
from ..retrieval import models
from ..retrieval.hybrid import retrieve
from ..retrieval.index import INDEX
from ..store import db
from .metrics import is_relevant, percentile, retrieval_metrics, summarize

GOLD = Path(settings.eval_dir) / "gold.jsonl"
REPORTS = Path(settings.eval_dir) / "reports"
_RUNNING = {"active": False, "progress": 0, "total": 0, "started": None}
QUIET_S = 120                   # the automatic weekly run waits until nobody asked anything for this long
_last_question = 0.0


def someone_is_asking() -> None:
    """Called for every real question, so that the automatic run never slows the app down while it is in use."""
    global _last_question
    _last_question = time.time()


def load_gold() -> list[dict]:
    if not GOLD.exists():
        return []
    return [json.loads(l) for l in GOLD.read_text(encoding="utf-8").splitlines() if l.strip()]


def status() -> dict:
    return dict(_RUNNING)


def routed_retrieval(q: str) -> tuple[list[dict], list[str]]:
    """The same steps as the live app: expand, route, search all documents with the router's nudge, assign agents."""
    from ..agents.evidence import assign, find
    from ..retrieval.expand import expand
    e = expand(q)
    routed = route(e)["agents"]
    ps, _ = find(e, None, routed)
    return ps, list(assign(ps, routed)) or routed


def sample_gold(n: int) -> list[dict]:
    """n questions spread over the whole test set (every agent), about 1 in 6 of them out of scope."""
    allq = load_gold()
    ans = [g for g in allq if g.get("answerable", True)]
    out_ = [g for g in allq if not g.get("answerable", True)]
    n_out = max(1, n // 6)
    n_ans = n - n_out
    return ans[::max(1, len(ans) // n_ans)][:n_ans] + out_[:n_out]


async def run_eval(trigger: str = "manual", limit: int | None = None, retrieval_only: bool = False,
                   delay: float = 0.0, log=print, sample: int | None = None) -> dict:
    if _RUNNING["active"]:
        raise RuntimeError("An evaluation is already running.")
    gold = sample_gold(sample) if sample else (load_gold()[:limit] if limit else load_gold())
    _RUNNING.update(active=True, progress=0, total=len(gold), started=db.now())
    k = settings.top_k_final
    rows, t_start = [], time.time()
    judge_ok = settings.eval_use_llm_judge and bool(CHAIN.configured()) and not retrieval_only
    try:
        for n, g in enumerate(gold, start=1):
            while trigger in ("weekly", "catch-up") and time.time() - _last_question < QUIET_S:
                await asyncio.sleep(3)
            row = {"id": g["id"], "question": g["question"], "domain": g.get("domain"),
                   "answerable": g.get("answerable", True)}
            ts = time.time()
            passages, agents = await asyncio.to_thread(routed_retrieval, g["question"])
            row["retrieval_ms"] = int((time.time() - ts) * 1000)
            row["routed_agents"] = agents
            if row["answerable"]:
                row["routing_correct"] = float(g.get("domain") in agents) if g.get("domain") else None
                row.update(retrieval_metrics(passages, g, k))
                glob, _ = await asyncio.to_thread(retrieve, g["question"], None)
                row["global_hit@k"] = retrieval_metrics(glob, g, k)[f"hit@{k}"]
            row["top_passages"] = [{"doc_id": p["doc_id"], "pages": [p["page_start"], p["page_end"]],
                                    "rerank": p["rerank"], "relevant": is_relevant(p, g) if row["answerable"] else None}
                                   for p in passages[:3]]
            if not retrieval_only:
                res = await orchestrator.answer(g["question"], use_cache=False, log=False)
                row.update({"answer": res["answer"], "abstained": res["not_found"], "provider": res["provider"],
                            "degraded": res["degraded"], "confidence": res["confidence"],
                            "confidence_label": res["confidence_label"],
                            "latency_ms": res["timings"]["total_ms"]})
                if row["answerable"]:
                    row["abstention_correct"] = float(not res["not_found"])
                    if not res["not_found"]:
                        ver = res["why"].get("verification") or {}
                        row["faithfulness"] = ver.get("support_ratio")
                        row["key_fact_score"] = orchestrator.key_fact_score(res["answer"], g.get("key_facts", []))
                        cited = [s for s in res["sources"] if s["used"]]
                        row["citation_precision"] = (sum(is_relevant(s, g) for s in cited) / len(cited)) if cited else 0.0
                        qa = models.embed_texts_plain([g["question"], res["answer"]])
                        row["answer_relevancy"] = round(float(np.dot(qa[0], qa[1])), 4)
                        if judge_ok and g.get("reference"):
                            try:
                                sysm, usr = prompts.eval_judge(g["question"], g["reference"], res["answer"])
                                r = await CHAIN.generate(sysm, usr, avoid=res["provider"])
                                row["llm_correctness"] = float(parse_json(r.text).get("correctness"))
                            except Exception as e:  # noqa: BLE001
                                row["judge_error"] = str(e)[:120]
                else:
                    row["abstention_correct"] = float(res["not_found"])
                if delay:
                    await asyncio.sleep(delay)          # stay under free-tier rate limits
            rows.append(row)
            _RUNNING["progress"] = n
            log(f"[{n}/{len(gold)}] {g['id']} hit@{k}={row.get(f'hit@{k}')} "
                f"kf={row.get('key_fact_score')} abst_ok={row.get('abstention_correct')}")
    finally:
        _RUNNING["active"] = False

    ans = [r for r in rows if r["answerable"]]
    una = [r for r in rows if not r["answerable"]]
    m = {
        "retriever": {
            "hit@1": summarize([r["hit@1"] for r in ans]), "hit@3": summarize([r["hit@3"] for r in ans]),
            f"hit@{k}": summarize([r[f"hit@{k}"] for r in ans]),
            f"recall@{k}": summarize([r[f"recall@{k}"] for r in ans]),
            f"precision@{k}": summarize([r[f"precision@{k}"] for r in ans]),
            "mrr": summarize([r["mrr"] for r in ans]), f"ndcg@{k}": summarize([r[f"ndcg@{k}"] for r in ans]),
            "routing_accuracy": summarize([r.get("routing_correct") for r in ans]),
            f"global_hit@{k}_no_router": summarize([r.get("global_hit@k") for r in ans]),
            "retrieval_p50_ms": percentile([r["retrieval_ms"] for r in rows], 0.5),
            "retrieval_p95_ms": percentile([r["retrieval_ms"] for r in rows], 0.95),
        },
        "dataset": {"questions": len(rows), "answerable": len(ans), "unanswerable": len(una),
                    "documents_covered": len({d for g in load_gold() for d in g.get("gold_docs", [])})},
    }
    if not retrieval_only:
        m["generator"] = {
            "faithfulness": summarize([r.get("faithfulness") for r in ans]),
            "key_fact_correctness": summarize([r.get("key_fact_score") for r in ans]),
            "llm_judge_correctness": summarize([r.get("llm_correctness") for r in ans]),
            "answer_relevancy": summarize([r.get("answer_relevancy") for r in ans]),
            "citation_precision": summarize([r.get("citation_precision") for r in ans]),
            "answer_rate_in_scope": summarize([r.get("abstention_correct") for r in ans]),
            "refusal_rate_out_of_scope": summarize([r.get("abstention_correct") for r in una]),
            "degraded_rate": summarize([float(r.get("degraded", False)) for r in rows]),
            "latency_p50_ms": percentile([r.get("latency_ms") for r in rows], 0.5),
            "latency_p95_ms": percentile([r.get("latency_ms") for r in rows], 0.95),
        }
        # is the confidence label honest? answers marked High should be right more often than Medium, and Medium than Low
        m["calibration"] = {lab: {"answers": len(x), "key_facts": summarize([r["key_fact_score"] for r in x])}
                            for lab in ("High", "Medium", "Low")
                            if (x := [r for r in ans if r.get("confidence_label") == lab and r.get("key_fact_score") is not None])}
        provs = [r.get("provider") for r in rows]
        m["generator"]["providers"] = {p: provs.count(p) for p in set(provs)}
    report = {"metrics": m, "rows": rows, "params": settings.scaling_params(),
              "duration_s": int(time.time() - t_start), "trigger": trigger, "corpus_version": INDEX.version}
    with db.engine().begin() as c:
        rid = c.execute(insert(db.eval_runs).values(
            created_at=db.now(), trigger=trigger, n_questions=len(rows), metrics=m, report=report,
            corpus_version=INDEX.version, judge="llm" if judge_ok else "none")).inserted_primary_key[0]
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / f"eval_{rid:04d}_{db.now().replace(':', '-')}.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    report["id"] = rid
    return report


def history(limit: int = 30) -> list[dict]:
    with db.engine().connect() as c:
        rs = c.execute(select(db.eval_runs.c.id, db.eval_runs.c.created_at, db.eval_runs.c.trigger,
                              db.eval_runs.c.n_questions, db.eval_runs.c.metrics, db.eval_runs.c.judge)
                       .order_by(db.eval_runs.c.created_at.desc(), db.eval_runs.c.id.desc()).limit(limit)).all()
    return [dict(r._mapping) for r in rs]


def get_run(run_id: int) -> dict | None:
    with db.engine().connect() as c:
        r = c.execute(select(db.eval_runs).where(db.eval_runs.c.id == run_id)).first()
    return dict(r._mapping) if r else None
