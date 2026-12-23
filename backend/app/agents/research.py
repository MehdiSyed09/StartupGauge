"""DEEP RESEARCH AGENT: one big question -> a plan -> several small questions -> one cited report.

  "What do I need before I launch a food delivery app?"
    1. PLAN       the topic is broken into 3 to 5 separate questions (by an AI model; by rules when offline)
    2. INVESTIGATE every question goes through the full pipeline on its own: routing, search, evidence gate, answer,
                  fact check. So every guardrail that protects a normal answer protects every section of the report.
    3. MERGE      sections are joined and citations renumbered, so [7] means one passage in the whole report
    4. SUMMARISE  a short summary is written from the finished sections only, then fact-checked like any other text;
                  if a sentence in it is not backed by a source, it is left out
    5. GAPS       questions the documents could not answer are listed openly instead of being filled with guesses

It is the top step of knowledge escalation: normal answer -> search again with other words -> all documents -> deep research.
"""
from __future__ import annotations

import asyncio
import re
import time
import uuid
from typing import Callable

from ..config import settings
from ..llm import prompts
from ..llm.providers import CHAIN, parse_json
from ..retrieval import models
from ..retrieval.authority import weights
from ..retrieval.index import INDEX
from ..retrieval.multiquery import split_question
from . import orchestrator as orc
from .memory import record
from .registry import agent_of
from .related import closest_per_agent
from .result import Turn
from .router import route
from .verifier import verify_local
from .wording import NOT_FOUND_TEXT, URDU, clean_output

_CIT = re.compile(r"\[(\d+)\]")


def plan_offline(q: str) -> list[str]:
    """No AI model: the question itself, then for each specialist (best match first) the closest question the documents
    are known to answer. General rather than tailored, but every section has something real to report."""
    parts = split_question(q)
    vec = models.embed_texts_plain([q])[0]
    ranked = list(route(q)["scores"])                       # specialists, best match first
    return list(dict.fromkeys(parts + closest_per_agent(vec, ranked, q)))


async def plan(q: str, profile: dict | None, use_ai: bool, events: list) -> tuple[list[str], str]:
    if use_ai:
        try:
            sysm, usr = prompts.research_plan(q, profile, settings.research_questions)
            r = await CHAIN.generate(sysm, usr)
            events += [dict(e, role="plan") for e in r.events]
            qs = [str(x).strip() for x in parse_json(r.text).get("questions", []) if len(str(x).split()) >= 3]
            if len(qs) >= 2:
                return list(dict.fromkeys(qs))[: settings.research_questions], "ai"
        except Exception as e:  # noqa: BLE001
            events.append({"provider": "plan", "status": "error", "error": str(e)[:120]})
    return (await asyncio.to_thread(plan_offline, q))[: settings.research_questions], "rules"


async def research(question: str, *, profile: dict | None = None, mode: str = "auto", user_id: str | None = None,
                   request_id: str | None = None, on_event: Callable[[dict], None] | None = None, log: bool = True,
                   prefs: dict | None = None, profile_agents: list[str] | None = None, search_extra: str | None = None,
                   workspace_id: str | None = None) -> dict:
    t0, events = time.time(), []
    request_id = request_id or uuid.uuid4().hex
    question = question.strip()[: settings.max_question_chars]

    def emit(stage: str, detail: str = ""):
        if on_event:
            on_event({"type": "stage", "stage": stage, "detail": detail, "ms": int((time.time() - t0) * 1000)})

    # greetings, off-topic, unlawful and rule-breaking messages take their normal route: nothing to research
    early = await orc.screen(Turn(question, request_id, mode, user_id, workspace_id, prefs=prefs or {}, log=log))
    if early:
        return early
    use_ai = mode != "offline" and bool(CHAIN.configured())
    emit("plan", "")
    questions, how = await plan(question, profile, use_ai, events)
    emit("plan", " | ".join(questions))

    gate, done = asyncio.Semaphore(2), 0                    # two at a time: free AI plans allow few requests per minute

    async def investigate(q: str) -> dict:
        nonlocal done
        async with gate:
            r = await orc.answer(q, profile=profile, mode=mode, user_id=user_id, use_cache=False, log=False, prefs=prefs,
                                 profile_agents=profile_agents, search_extra=search_extra, workspace_id=workspace_id,
                                 judge=False, related=False)
        done += 1
        emit("investigate", f"{done} / {len(questions)}")
        return r

    outs = await asyncio.gather(*(investigate(q) for q in questions), return_exceptions=True)

    passages, number, sections, sentences, gaps, agents, withheld = [], {}, [], [], [], [], 0
    for q, r in zip(questions, outs):
        if isinstance(r, Exception) or r["not_found"]:
            if q != question or how == "ai":         # offline, the request itself is only tried as one of the questions
                gaps.append(q)
            continue
        local = {}
        for s in r["sources"]:
            if not s["used"]:
                continue
            key = (s["doc_id"], s["page_start"], s["text"][:80])
            if key not in number:
                passages.append(s)
                number[key] = len(passages)
            local[s["n"]] = number[key]
        text = re.sub(r"\n\n\*Up to date\?.*", "", r["answer"], flags=re.S)
        text = re.sub(r"(?m)^#+\s*", "", _CIT.sub(lambda m, new=local: f"[{new[int(m[1])]}]" if int(m[1]) in new else "", text))
        sections.append({"question": q, "text": text.strip(), "confidence": r["confidence"], "label": r["confidence_label"],
                         "agents": [a["name"] for a in r["agents"]], "provider": r["provider"]})
        agents += [a["key"] for a in r["agents"]]
        withheld += r.get("withheld") or 0
        for s in (r["why"]["verification"] or {}).get("sentences", []):
            sentences.append({**s, "citations": [local[c] for c in s["citations"] if c in local]})
        events += r["why"]["llm_events"]
    for i, s in enumerate(passages, 1):
        s["n"] = i

    ai_written = any(s["provider"] not in ("offline", "none") for s in sections)
    summary = ""
    if len(sections) > 1 and ai_written:
        emit("synthesize", "writing the summary")
        try:
            sysm, usr = prompts.research_summary(question, sections, prefs)
            r = await CHAIN.generate(sysm, usr)
            events += [dict(e, role="summary") for e in r.events]
            summary = clean_output(str(parse_json(r.text).get("summary", "")).strip())
            emit("verify", "checking the summary against the sources")
            ver = await asyncio.to_thread(verify_local, summary, passages, question)
            good = [s for s in ver["sentences"] if s["numbers_ok"] and s["citations"]]
            if len(good) < len(ver["sentences"]):           # keep only what is cited and has the right numbers
                summary = " ".join(f"{s['sentence'].rstrip('.')} " + "".join(f"[{c}]" for c in s["citations"]) + "." for s in good)
        except Exception as e:  # noqa: BLE001
            events.append({"provider": "summary", "status": "error", "error": str(e)[:120]})
            summary = ""

    ur = bool(URDU.search(question)) or (prefs or {}).get("language") == "ur"
    head = {"sum": "خلاصہ" if ur else "Summary", "gap": "دستاویزات میں نہیں ملا" if ur else "Not in our documents"}
    out = ([f"## {head['sum']}", summary] if summary else [])
    for s in sections:
        out += [f"## {s['question']}", s["text"]]
    if gaps and sections:
        out += [f"## {head['gap']}", "\n".join(f"- {g}" for g in gaps)]
    text = "\n\n".join(out) if sections else NOT_FOUND_TEXT

    factual = [s for s in sentences if not s.get("meta")]
    share = lambda f: round(sum(1 for s in factual if f(s)) / len(factual), 3) if factual else 1.0  # noqa: E731
    ver = {"method": "every section checked on its own", "sentences": sentences, "support_ratio": share(lambda s: s["supported"]),
           "citation_coverage": share(lambda s: bool(s["citations"])), "numbers_ok": all(s["numbers_ok"] for s in factual)}
    # confidence of a report: the average section, lowered by the share of planned questions that stayed open
    conf = round(sum(s["confidence"] for s in sections) / len(questions), 3) if sections else 0.0
    keys = list(dict.fromkeys(agents))
    w = weights(passages)
    for s in passages:
        s["weight"] = w.get(s["n"])
    result = {
        "request_id": request_id, "question": question, "language": "ur" if ur else "en", "answer": text,
        "not_found": not sections, "confidence": conf,
        "confidence_label": "Not found" if not sections else "High" if conf >= 0.75 and all(s["label"] == "High" for s in sections) else "Medium" if conf >= 0.5 else "Low",
        "degraded": use_ai and not ai_written and bool(sections),
        "provider": next((s["provider"] for s in sections if s["provider"] not in ("offline", "none")), "offline" if sections else "none"),
        "model": None, "agents": [{"key": k, "name": agent_of(k).name} for k in keys],
        "why": {"summary": "", "routing": {"agents": keys, "scores": {}, "reason": ""}, "drafts": [], "verification": ver,
                "judge": None, "llm_events": events},
        "sources": passages, "timings": {"total_ms": int((time.time() - t0) * 1000)}, "test_set_match": None, "cached": None,
        "corpus_version": INDEX.version, "route": "in_scope", "suggestions": [], "withheld": withheld,
        "personalised": bool(profile),
        "research": {"plan": questions, "planned_by": how, "gaps": gaps,
                     "sections": [{k: s[k] for k in ("question", "confidence", "label", "agents")} for s in sections]},
    }
    if log:
        record(result, question, models.embed_texts_plain([question])[0], user_id, personal=True, workspace_id=workspace_id)
    return result
