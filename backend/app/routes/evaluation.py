"""Evaluation: running the test set, its history, the questions waiting for approval, and the saved experiments."""
from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel

from ..agents import orchestrator
from ..auth import require_admin
from ..config import settings
from ..evaluation import dataset, runner
from ..evaluation.stats_page import load_experiments
from ..llm.providers import CHAIN

router = APIRouter()


class EvalIn(BaseModel):
    limit: int | None = None
    retrieval_only: bool = False


class ApproveIn(BaseModel):
    question: str | None = None
    answer: str | None = None
    doc_ids: list[str] | None = None
    key_facts: list | None = None
    gold_pages: list[int] | None = None
    answerable: bool | None = None


@router.post("/api/eval/run")
async def eval_run(body: EvalIn, bg: BackgroundTasks, _admin=Depends(require_admin)):
    if runner.status()["active"]:
        raise HTTPException(409, "An evaluation is already running.")
    bg.add_task(runner.run_eval, "manual", body.limit, body.retrieval_only, 2.0 if CHAIN.configured() else 0.0,
                lambda *_: None)
    return {"started": True, "questions": len(runner.load_gold()[: body.limit] if body.limit else runner.load_gold())}


@router.get("/api/eval/status")
async def eval_status():
    return runner.status()


@router.get("/api/eval/runs")
async def eval_runs(_admin=Depends(require_admin)):
    return runner.history()


@router.get("/api/eval/runs/{run_id}")
async def eval_run_detail(run_id: int, _admin=Depends(require_admin)):
    r = runner.get_run(run_id)
    if not r:
        raise HTTPException(404)
    return r


@router.get("/api/eval/gold")
async def eval_gold(_admin=Depends(require_admin)):
    return runner.load_gold()


@router.get("/api/eval/candidates")
async def eval_candidates(status: str = "pending", _admin=Depends(require_admin)):
    return dataset.list_candidates(status)


@router.post("/api/eval/candidates")
async def eval_add_candidate(body: ApproveIn, _admin=Depends(require_admin)):
    if not body.question:
        raise HTTPException(400, "Please type a question.")
    return {"id": dataset.add_candidate("manual", body.question, body.answer or "", body.doc_ids or [],
                                        body.key_facts or [])}


@router.post("/api/eval/candidates/{cid}/approve")
async def eval_approve(cid: int, body: ApproveIn, _admin=Depends(require_admin)):
    entry = dataset.approve(cid, body.model_dump())
    await asyncio.to_thread(orchestrator.MEMORY.load)
    return entry


@router.post("/api/eval/candidates/{cid}/reject")
async def eval_reject(cid: int, _admin=Depends(require_admin)):
    dataset.reject(cid)
    return {"ok": True}


@router.get("/api/experiments")
async def experiments(_admin=Depends(require_admin)):
    """Results of the comparison experiments (scripts/experiments.py): with vs without context,
    index types, vector databases, ranking consistency, local model quality."""
    return load_experiments(Path(settings.eval_dir) / "experiments")
