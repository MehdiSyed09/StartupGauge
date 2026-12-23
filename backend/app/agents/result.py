"""The shape of a finished answer, and how sure we are of it."""
from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Callable

from ..config import settings
from ..retrieval.authority import kind_of, label_of, weights, year_of
from ..retrieval.index import INDEX
from ..retrieval.statutes import STATUTES
from .registry import agent_of
from .wording import clean_output, evidence_spans, key_fact_score


@dataclass
class Turn:
    """One question on its way through the pipeline. Every stage reads what the earlier ones wrote here."""
    question: str
    request_id: str
    mode: str = "auto"
    user_id: str | None = None
    workspace_id: str | None = None
    profile: dict | None = None
    profile_agents: list[str] | None = None
    search_extra: str | None = None
    history: list[dict] | None = None
    summary: str | None = None
    prefs: dict = field(default_factory=dict)
    log: bool = True
    on_event: Callable[[dict], None] | None = None

    started: float = field(default_factory=time.time)
    timings: dict = field(default_factory=dict)
    events: list = field(default_factory=list)       # every AI call that was tried
    q_vec: object = None
    has_org_docs: bool = False
    language: str = "en"
    use_ai: bool = False
    meaning_only: bool = False                       # Urdu without a translator: search by meaning alone
    standalone: str = ""                             # the question in English, readable without the conversation
    gold: dict | None = None                         # the matching question of the test set, if any

    parts: list[str] = field(default_factory=list)
    missing_parts: list[str] = field(default_factory=list)
    routing: dict = field(default_factory=dict)
    steps: list[str] = field(default_factory=lambda: ["specialists"])      # how far the search had to go
    passages: list[dict] = field(default_factory=list)
    org_passages: list[dict] = field(default_factory=list)
    note: str = ""                                   # something the search found out that the reader must know

    def emit(self, stage: str, detail: str = "") -> None:
        if self.on_event:
            self.on_event({"type": "stage", "stage": stage, "detail": detail, "ms": self.elapsed()})

    def elapsed(self) -> int:
        return int((time.time() - self.started) * 1000)

    def has_time(self) -> bool:
        """Extra AI steps (second look, second judge, repair) are skipped when a question already took long."""
        return self.elapsed() < settings.extra_steps_within_s * 1000

    def failed(self, step: str, e: Exception) -> None:
        self.events.append({"provider": step, "status": "error", "error": f"{type(e).__name__}: {str(e)[:120]}"})

    @property
    def personal(self) -> bool:
        """An answer shaped by a profile, a conversation or an organization's files is never reused for anyone else."""
        return bool(self.profile or self.history or self.has_org_docs)


def sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


FEATURES = ["best score", "second score", "meaning match", "passages above the bar"]


def features(passages: list[dict]) -> list[float]:
    """What the search result looks like, in four numbers. scripts/calibrate_confidence.py learns from the same ones."""
    s = sorted((p["rerank"] for p in passages), reverse=True) or [-10.0]
    top = max(passages, key=lambda p: p["rerank"], default={})
    return [s[0], s[1] if len(s) > 1 else -10.0, top.get("dense_sim") or 0.0,
            float(sum(x >= settings.abstain_rerank_logit for x in s))]


@lru_cache(maxsize=1)
def _calibration() -> dict | None:
    f = Path(settings.eval_dir) / "calibration.json"
    try:
        c = json.loads(f.read_text(encoding="utf-8"))
        return c if c["features"] == FEATURES else None
    except (OSError, ValueError, KeyError):
        return None


def evidence_strength(passages: list[dict]) -> float:
    """The chance that these passages hold the answer, as measured on questions with a known answer."""
    if passages and passages[0].get("looked_up"):
        return 0.97                               # the section the question named, opened directly
    x, c = features(passages), _calibration()
    if not c:
        return sigmoid(x[0] / 2)
    return sigmoid(sum(w * (v - m) / s for w, v, m, s in zip(c["weights"], x, c["mean"], c["std"])) + c["weights"][-1])


def label_for(c: float) -> str:
    return "High" if c >= 0.75 else "Medium" if c >= 0.5 else "Low"


def confidence(passages: list[dict], ver: dict, degraded: bool) -> float:
    """The chance that the passages hold the answer, lowered for every sentence the fact check could not match."""
    c = evidence_strength(passages) * (0.25 + 0.6 * ver["support_ratio"] + 0.15 * ver["citation_coverage"])
    if not ver["numbers_ok"]:
        c = min(c, 0.45)
    return round(min(c, 0.85) if degraded else c, 3)


def _section(p: dict, spans: list[list[int]] | None) -> str:
    """The section the quoted sentences stand in. A passage can start in section 28 and hold all of section 29."""
    names = [s.label for a, _ in spans or [] if (s := STATUTES.section_at(p, a))]
    return "; ".join(list(dict.fromkeys(names))[:2]) or p["section"]


def sources_of(passages: list[dict], used: set[int], sentences: list[dict]) -> list[dict]:
    out = []
    for i, p in enumerate(passages, start=1):
        s = {"n": i, "used": i in used, "doc_id": p["doc_id"], "title": p["title"], "domain": p["domain"], "section": p["section"],
             "page_start": p["page_start"], "page_end": p["page_end"], "text": clean_output(p["text"]), "rerank": p["rerank"],
             "dense_rank": p["dense_rank"], "bm25_rank": p["bm25_rank"], "dense_sim": p["dense_sim"],
             "kind": kind_of(p["title"], p["domain"]), "kind_label": label_of(p["title"], p["domain"])}
        if (y := year_of(p["title"], p["domain"])):
            s["year"] = y
        if p.get("before") or p.get("after"):
            s["context_pages"] = [p.get("context_start", p["page_start"]), p.get("context_end", p["page_end"])]
        if p.get("file_id"):
            s["file_id"] = p["file_id"]
        if s["used"]:
            s["spans"] = evidence_spans(s["text"], [c["sentence"] for c in sentences if i in c.get("citations", [])])
            s["section"] = _section(p, s["spans"])
        out.append(s)
    for n, w in weights(out).items():
        out[n - 1]["weight"] = w
    return out


def build(t: Turn, text: str, *, label: str, confidence: float, not_found: bool, reasoning: str = "", route: str = "in_scope",
          passages: list[dict] | None = None, used: set[int] | None = None, ver: dict | None = None, judge: str | None = None,
          provider: str = "none", model: str | None = None, degraded: bool = False, drafts: list[dict] | None = None,
          agents: list[str] | None = None, **extra) -> dict:
    t.timings["total_ms"] = t.elapsed()
    match = None
    if t.gold and not not_found:
        match = {"gold_id": t.gold["id"], "gold_question": t.gold["question"],
                 "key_fact_score": key_fact_score(text, t.gold.get("key_facts", []))}
    return {
        "request_id": t.request_id, "question": t.question, "language": t.language, "answer": text, "not_found": not_found,
        "confidence": confidence, "confidence_label": label, "degraded": degraded, "provider": provider, "model": model,
        "agents": [{"key": a, "name": agent_of(a).name} for a in (t.routing.get("agents", []) if agents is None else agents)],
        "why": {
            "summary": reasoning, "routing": t.routing,
            "drafts": [{"agent": d.get("agent_name"), "provider": d.get("provider", "offline"), "not_found": bool(d.get("not_found"))}
                       for d in drafts or []],
            "verification": ver or {}, "judge": judge, "llm_events": t.events,
        },
        "sources": sources_of(passages or [], used or set(), (ver or {}).get("sentences", [])),
        "timings": t.timings, "test_set_match": match, "cached": None, "corpus_version": INDEX.version, "route": route,
        "suggestions": [], "related": [], "steps": t.steps if passages or not_found and route == "in_scope" else [], "withheld": 0,
        "calculations": [], "clarify": None, "partial": False, "repaired": False, **extra,
    }


