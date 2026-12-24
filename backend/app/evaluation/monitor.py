"""DEVIATION MONITOR: is the system still doing its job? (detect -> analyse -> refine -> revalidate)

Three checks, all offline and explainable, no AI model needed:

  1. quality gate   : every evaluation run is compared with the accepted baseline (eval/baseline.json). A score that
                      drops by more than its tolerance fails the gate, on the page and in the weekly GitHub check.
  2. live drift     : the last 7 days of real questions against the 28 days before. Rates (not found, low confidence,
                      thumbs down, no AI) are compared with a two-proportion z-test, so a small sample never raises an
                      alarm; the topics are compared with the population stability index (PSI) of the consulted agents.
  3. knowledge gaps : in-scope questions we failed on are grouped by meaning (embeddings), so the team sees "8 people
                      asked about import licences" instead of 8 separate rows, and knows which document to add next.
"""
from __future__ import annotations

import datetime as dt
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np
from fastapi import APIRouter, Depends
from sqlalchemy import select

from ..agents.registry import AGENTS
from ..auth import require_admin
from ..config import settings
from ..store import db

router = APIRouter(prefix="/api", tags=["monitor"])
BASELINE = Path(settings.eval_dir) / "baseline.json"
MIN_N = 20                   # fewer questions than this on either side: "not enough data", never an alarm
GROUP_SIM = 0.88             # two failed questions this close are about the same thing


# ------------------------------------------------------------------ 1. quality gate
def load_baseline() -> dict:
    return json.loads(BASELINE.read_text(encoding="utf-8")) if BASELINE.exists() else {}


def gate(metrics: dict, ai: bool | None = None) -> dict:
    """Compares one run with the baseline. Offline extracts and AI answers have different baselines."""
    base = load_baseline()
    gen = metrics.get("generator") or {}
    if ai is None:
        ai = any(p in (gen.get("providers") or {}) for p in ("gemini", "groq", "ollama"))
    checks = []
    for part, wanted in (("retriever", base.get("retriever", {})),
                         ("generator", base.get("generator_ai" if ai else "generator_offline", {}))):
        have = metrics.get(part)
        if not have:
            continue
        for name, spec in wanted.items():
            v = have.get(name)
            ok = v is not None and v >= spec["min"]
            checks.append({"part": part, "metric": name, "value": v, "min": spec["min"], "ok": ok})
    return {"passed": bool(checks) and all(c["ok"] for c in checks), "checks": checks, "ai": ai}


# ------------------------------------------------------------------ 2. live drift
def z_test(a_bad: int, a_n: int, b_bad: int, b_n: int) -> float:
    """z of (rate now - rate before): above 1.96 the rise is unlikely to be chance (95%)."""
    if not a_n or not b_n:
        return 0.0
    p = (a_bad + b_bad) / (a_n + b_n)
    se = math.sqrt(p * (1 - p) * (1 / a_n + 1 / b_n))
    return (a_bad / a_n - b_bad / b_n) / se if se else 0.0


def psi(now: Counter, before: Counter, keys: list[str]) -> float:
    """Population stability index: below 0.1 steady, 0.1 to 0.25 watch, above 0.25 the mix has changed."""
    n, b, k = sum(now.values()), sum(before.values()), len(keys)
    out = 0.0
    for key in keys:
        p, q = (now[key] + 0.5) / (n + 0.5 * k), (before[key] + 0.5) / (b + 0.5 * k)
        out += (p - q) * math.log(p / q)
    return out


RATES = [("not_found", "Not in the documents"), ("low", "Low confidence"), ("down", "Thumbs down"),
         ("no_ai", "AI writer not reached")]


def _flags(r) -> dict:
    scope = (r.route or "in_scope") == "in_scope"
    return {"not_found": scope and bool(r.abstained), "low": scope and not r.abstained and r.confidence_label == "Low",
            "down": r.feedback == -1, "no_ai": bool(r.degraded)}


def drift(rows: list) -> dict:
    edge = (dt.datetime.now() - dt.timedelta(days=7)).isoformat(timespec="seconds")
    now, before = [r for r in rows if r.created_at >= edge], [r for r in rows if r.created_at < edge]
    enough = len(now) >= MIN_N and len(before) >= MIN_N
    signals = []
    for key, label in RATES:
        a, b = sum(_flags(r)[key] for r in now), sum(_flags(r)[key] for r in before)
        z = z_test(a, len(now), b, len(before))
        state = "unknown" if not enough else "drift" if z > 2.58 else "watch" if z > 1.96 else "steady"
        signals.append({"key": key, "label": label, "now": round(a / len(now), 3) if now else None,
                        "before": round(b / len(before), 3) if before else None, "z": round(z, 2), "state": state})
    keys = list(AGENTS)
    mix = [Counter(a for r in side for a in (r.agents or []) if a in AGENTS) for side in (now, before)]
    p = psi(mix[0], mix[1], keys) if enough else 0.0
    topic = {"psi": round(p, 3), "state": "unknown" if not enough else "drift" if p > 0.25 else "watch" if p > 0.1 else "steady",
             "agents": [{"agent": k, "now": round(mix[0][k] / (sum(mix[0].values()) or 1), 3),
                         "before": round(mix[1][k] / (sum(mix[1].values()) or 1), 3)} for k in keys]}
    states = [s["state"] for s in signals] + [topic["state"]]
    return {"questions_now": len(now), "questions_before": len(before), "min_questions": MIN_N,
            "state": "unknown" if not enough else "drift" if "drift" in states else "watch" if "watch" in states else "steady",
            "signals": signals, "topics": topic}


# ------------------------------------------------------------------ 3. knowledge gaps
def gaps(rows: list, limit: int = 8) -> list[dict]:
    bad = [r for r in rows if (_flags(r)["not_found"] or _flags(r)["low"] or _flags(r)["down"]) and r.q_embedding][:400]
    if not bad:
        return []
    vecs = np.vstack([np.frombuffer(r.q_embedding, dtype=np.float32) for r in bad])
    groups: list[dict] = []
    for i in range(len(bad)):                      # newest first: join the closest group, or start a new one
        best, sim = None, GROUP_SIM
        for g in groups:
            c = g["sum"] / (np.linalg.norm(g["sum"]) or 1)
            s = float(c @ vecs[i])
            if s >= sim:
                best, sim = g, s
        if best is None:
            groups.append({"sum": vecs[i].copy(), "ids": [i]})
        else:
            best["sum"] += vecs[i]
            best["ids"].append(i)
    out = []
    for g in sorted(groups, key=lambda g: -len(g["ids"]))[:limit]:
        c = g["sum"] / (np.linalg.norm(g["sum"]) or 1)
        order = sorted(g["ids"], key=lambda i: -float(c @ vecs[i]))
        asked = list(dict.fromkeys(bad[i].question for i in order))
        out.append({"count": len(g["ids"]), "topic": asked[0], "examples": asked[1:4],
                    "agents": [a for a, _ in Counter(a for i in g["ids"] for a in (bad[i].agents or [])).most_common(2)],
                    "last": max(bad[i].created_at for i in g["ids"])})
    return out


def report() -> dict:
    from . import runner
    since = (dt.datetime.now() - dt.timedelta(days=35)).isoformat(timespec="seconds")
    q = db.query_log.c
    with db.engine().connect() as c:
        rows = c.execute(select(q.created_at, q.question, q.confidence_label, q.abstained, q.degraded, q.feedback, q.agents,
                                q.route, q.q_embedding).where(q.created_at >= since, q.user_id.is_not(None))
                         .order_by(q.id.desc()).limit(5000)).all()
    runs = []
    for r in runner.history(30):
        if r["created_at"] >= load_baseline().get("since", "") and (r["metrics"].get("dataset") or {}).get("questions", 0) >= 40:       # quick samples are not judged
            runs.append({"id": r["id"], "created_at": r["created_at"], "trigger": r["trigger"],
                         "full": bool(r["metrics"].get("generator")), **gate(r["metrics"])})
    # the newest full run decides; a newer check of the search alone only counts when it found something wrong
    shown = next((r for r in runs if r["full"] or not r["passed"]), runs[0] if runs else None)
    return {"gate": shown, "runs": runs[:12], "drift": drift(rows), "gaps": gaps(rows),
            "baseline": load_baseline().get("note", "")}


@router.get("/monitor")
def monitor(_admin=Depends(require_admin)) -> dict:
    return report()
