"""The evaluation around the app: what runs by itself, and which run the pages show."""
import asyncio
import json
import sqlite3
from contextlib import closing

import pytest
from app.evaluation import monitor, runner, scheduler
from app.store import db
from sqlalchemy import create_engine, insert, select

GOOD = {"hit@1": 0.9, "hit@6": 0.95, "mrr": 0.9, "ndcg@6": 0.9, "routing_accuracy": 1.0}
ANSWERS = {"key_fact_correctness": 0.95, "citation_precision": 0.9, "answer_rate_in_scope": 1.0, "refusal_rate_out_of_scope": 1.0,
           "providers": {"gemini": 60}}


@pytest.mark.parametrize("trigger, uses_ai", [("catch-up", False), ("weekly", True)])
def test_the_check_after_start_up_never_uses_the_ai_key(monkeypatch, trigger, uses_ai):
    seen = {"drafted": False}

    async def draft():
        seen["drafted"] = True
        return 0

    async def run(**kw):
        seen.update(kw)
        return {"metrics": {}}
    monkeypatch.setattr(scheduler.dataset, "synthesize_for_least_covered", draft)
    monkeypatch.setattr(scheduler.runner, "run_eval", run)
    asyncio.run(scheduler.weekly_job(trigger))
    assert seen["drafted"] is uses_ai and seen["retrieval_only"] is not uses_ai


def _run(i, search, answers=None):
    m = {"retriever": search, "dataset": {"questions": 60}, **({"generator": answers} if answers else {})}
    return {"id": i, "created_at": f"2027-01-{i:02d}T10:00:00", "trigger": "x", "n_questions": 60, "metrics": m, "judge": "none"}


@pytest.mark.parametrize("newest, shown, passed", [(GOOD, 1, True), ({**GOOD, "hit@1": 0.3}, 2, False)])
def test_a_check_of_the_search_hides_the_full_run_only_when_it_fails(monkeypatch, tmp_path, newest, shown, passed):
    eng = create_engine(f"sqlite:///{tmp_path}/m.db")
    db.metadata.create_all(eng)
    monkeypatch.setattr(db, "engine", lambda: eng)
    monkeypatch.setattr(runner, "history", lambda n=30: [_run(2, newest), _run(1, GOOD, ANSWERS)])
    g = monitor.report()["gate"]
    assert g["id"] == shown and g["passed"] is passed


def test_an_older_database_gets_the_new_runs_once(monkeypatch, tmp_path):
    (tmp_path / "data" / "seed").mkdir(parents=True)
    seed = create_engine(f"sqlite:///{tmp_path}/data/seed/knowledge.db")
    db.metadata.create_all(seed)
    rows = [{"created_at": f"2027-01-0{i}T10:00:00", "trigger": "full", "n_questions": 60, "metrics": {"n": i}, "report": {"rows": []},
             "corpus_version": "v", "judge": "none"} for i in (1, 2)]
    with seed.begin() as c:
        c.execute(insert(db.eval_runs), rows)
    mine = create_engine(f"sqlite:///{tmp_path}/mine.db")
    db.metadata.create_all(mine)
    with mine.begin() as c:
        c.execute(insert(db.eval_runs), [rows[0], {**rows[0], "created_at": "2027-01-05T10:00:00", "metrics": {"n": "own"}}])
    monkeypatch.setattr("app.config.ROOT", tmp_path)
    db._add_new_runs(mine)
    db._add_new_runs(mine)
    with mine.connect() as c:
        assert [m["n"] for m in c.execute(select(db.eval_runs.c.metrics).order_by(db.eval_runs.c.id)).scalars()] == [1, "own", 2]
    with closing(sqlite3.connect(tmp_path / "data/seed/knowledge.db")) as c:
        assert json.loads(c.execute("select metrics from eval_runs where id=2").fetchone()[0]) == {"n": 2}
