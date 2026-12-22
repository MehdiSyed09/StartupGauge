"""The multi-agent RAG pipeline (one function, `answer`).

  question
    -> cache / test-set comparison   (have we answered this before? is it in the test set?)
    -> language check                (Urdu -> translated for search, answered in Urdu)
    -> ROUTER                        (which specialist agents?)
    -> each SPECIALIST retrieves     (hybrid search in its own documents + rerank)
    -> evidence gate                 (nothing relevant -> "not in our documents", no AI call)
    -> each SPECIALIST drafts        (Gemini -> Groq -> offline extractive, in parallel)
    -> SYNTHESIZER                   (only when two agents answered)
    -> VERIFIER                      (citations, support, numbers; optional cross-model judge;
                                      a sentence with a number that is not in its source is withheld)
    -> confidence + explanation      (why this answer, from which passages, how sure)
    -> log                           (query_log table: feeds evaluation and the cache)
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
import time
import uuid
from pathlib import Path
from typing import Callable

import numpy as np
from sqlalchemy import insert, select

from ..config import settings
from ..llm import prompts
from ..llm.providers import CHAIN, AllProvidersFailed, parse_json
from ..retrieval import models
from ..retrieval.expand import expand
from ..retrieval.hybrid import retrieve
from ..retrieval.index import INDEX
from ..store import db
from .extractive import extractive_answer
from .. import orgkb
from .registry import agent_of
from .query_router import classify as classify_query, reply as route_reply, suggestions as route_suggestions
from .router import route
from .verifier import apply_llm_verdicts, split_sentences, verify_local, withhold_wrong_numbers
from ..security import injection_signals

URDU = re.compile(r"[؀-ۿ]")
_CIT = re.compile(r"\[(\d+)\]")
GUARD_TEXT = ("I can only help with questions about starting and running a business in Pakistan, answered from "
              "StartupGauge's documents. I can't change my instructions. Please ask your question in a normal way.")
_EMOJI = re.compile("[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F02F]")


def clean_output(text: str) -> str:
    """House style for every answer: no em dashes, no emojis, citations always written as [n]."""
    text = re.sub(r"\s*\u3010\s*(\d+)[^\u3011]*\u3011", r" [\1]", text)      # 【1】 or 【1†L3】 (gpt-oss style)
    text = re.sub(r"\[(\d+)\u2020[^\]]*\]", r"[\1]", text)                     # [1†source]
    for dash in ("\u2014", "\u2015", "\u23af", "\u2e3a", "\u2e3b"):     # em dash and look-alikes from PDFs
        text = text.replace(f" {dash} ", ", ").replace(f"{dash}(", " (").replace(dash, ", ")
    text = text.replace("\u2013", "-").replace(".,", ".").replace(" ,", ",")
    text = re.sub(r"(?<=\w) +\.(?=\s|$)", ".", text)          # "company ." from PDF text -> "company."
    return _EMOJI.sub("", text)


NOT_FOUND_TEXT = ("I could not find this in StartupGauge's verified documents, so I won't guess. "
                  "Try rephrasing, or ask about a specific law, tax or topic.")
WITHHELD_TEXT = ("I found related passages, but numbers in the drafted answer did not match them, so I have not shown it. "
                 "Open \"Why this answer?\" to read the passages, or ask the question in another way.")
WITHHELD_TEXT_UR = ("متعلقہ اقتباسات مل گئے ہیں، مگر تیار کیے گئے جواب کے اعداد ان سے میل نہیں کھاتے تھے، اس لیے جواب نہیں دکھایا گیا۔ "
                    "اقتباسات پڑھنے کے لیے \"Why this answer?\" کھولیں، یا سوال دوسرے انداز میں پوچھیں۔")
TIME_WORDS = re.compile(r"\b(latest|current(ly)?|today|now|this (year|month)|new(est)?|recent(ly)?|updated?|20(2[4-9]|3\d)|"
                        r"abhi|aaj|naya|nayi|taaza)\b|تازہ|نیا|موجودہ", re.I)


def _closest_titles(passages: list[dict], n: int = 3) -> list[str]:
    seen = []
    for p in passages:
        if p["title"] not in seen:
            seen.append(p["title"])
        if len(seen) == n:
            break
    return seen


# ------------------------------------------------------------------ memory of past questions
class QuestionMemory:
    """Past answered questions (for the answer cache) and the test set (for live checking)."""

    def __init__(self):
        self.log_ids: list[int] = []
        self.log_vecs = np.zeros((0, 384), dtype=np.float32)
        self.gold: list[dict] = []
        self.gold_vecs = np.zeros((0, 384), dtype=np.float32)

    def load(self):
        with db.engine().connect() as c:
            rows = c.execute(select(db.query_log.c.id, db.query_log.c.q_embedding).where(
                db.query_log.c.corpus_version == INDEX.version, db.query_log.c.abstained.is_(False),
                db.query_log.c.degraded.is_(False), db.query_log.c.cached_from.is_(None),
                db.query_log.c.confidence >= 0.6, db.query_log.c.personalised.isnot(True))).all()
        rows = [r for r in rows if r.q_embedding]
        self.log_ids = [r.id for r in rows]
        self.log_vecs = (np.vstack([np.frombuffer(r.q_embedding, dtype=np.float32) for r in rows])
                         if rows else np.zeros((0, 384), dtype=np.float32))
        gold_path = Path(settings.eval_dir) / "gold.jsonl"
        self.gold = [json.loads(l) for l in gold_path.read_text(encoding="utf-8").splitlines() if l.strip()] \
            if gold_path.exists() else []
        self.gold_vecs = models.embed_texts_plain([g["question"] for g in self.gold]) if self.gold else self.gold_vecs
        return self

    def add(self, log_id: int, vec: np.ndarray):
        self.log_ids.append(log_id)
        self.log_vecs = np.vstack([self.log_vecs, vec[None, :]])

    def nearest_log(self, vec) -> tuple[int | None, float]:
        if not len(self.log_ids):
            return None, 0.0
        sims = self.log_vecs @ vec
        i = int(np.argmax(sims))
        return self.log_ids[i], float(sims[i])

    def nearest_gold(self, vec) -> tuple[dict | None, float]:
        if not self.gold:
            return None, 0.0
        sims = self.gold_vecs @ vec
        i = int(np.argmax(sims))
        return self.gold[i], float(sims[i])


MEMORY = QuestionMemory()


def key_fact_score(answer: str, key_facts: list) -> float:
    """Share of the reference key facts present in an answer. A key fact is a list of
    acceptable spellings, e.g. ["thirty days", "30 days"]."""
    if not key_facts:
        return 0.0
    norm = lambda t: re.sub(r"\s*-\s*", "-", re.sub(r"\s+", " ", t.lower()))   # PDF text: "twenty -one" -> "twenty-one"
    a = " " + norm(answer) + " "
    hit = 0
    for fact in key_facts:
        alts = fact if isinstance(fact, list) else [fact]
        if any(norm(alt) in a for alt in alts):
            hit += 1
    return round(hit / len(key_facts), 3)


# ------------------------------------------------------------------ helpers
def _sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


_WHO = re.compile(r"\b(who|whom|whose)\b|\bwho's\b", re.I)


def _unknown_name(question: str) -> str | None:
    """For questions about a person ("who is ..."), the first name-like word that occurs in no
    document at all. Such a question cannot be answered from the knowledge base."""
    if not _WHO.search(question) or not INDEX.all or not INDEX.all.bm25:
        return None
    from ..retrieval.bm25 import tokenize
    stop = {"who", "whom", "whose", "is", "was", "are", "were", "the", "a", "an", "of", "in", "and", "did", "does",
            "current", "pakistan", "pakistani", "won", "which", "what"}
    for t in tokenize(question):
        if len(t) >= 3 and t not in stop and t.isalpha() and t not in INDEX.all.bm25.idf:
            return t
    return None


def _personal(q: str) -> bool:
    return bool(re.search(r"\b(i|me|my|we|our|us)\b", q.lower()))


def _search_query(q: str, profile: dict | None, history: list[dict] | None, extra: str | None = None) -> str:
    sq = q
    if history:
        last = next((h["content"] for h in reversed(history) if h.get("role") == "user"), "")
        if last and (len(q.split()) <= 7 or re.search(r"\b(it|this|that|they|them|those|these)\b", q.lower())):
            sq = f"{last} {q}"            # follow-up like "what about LLPs?" -> keep the topic
    if profile and _personal(q):
        sq += " " + (extra or " ".join(str(v) for v in profile.values() if isinstance(v, str))[:300])
    return sq


def _confidence(top_logit: float, ver: dict, degraded: bool) -> tuple[float, str]:
    retrieval = _sigmoid(top_logit / 2)
    c = 0.35 * retrieval + 0.45 * ver["support_ratio"] + 0.20 * ver["citation_coverage"]
    if not ver["numbers_ok"]:
        c = min(c, 0.45)
    c = round(min(c, 0.85) if degraded else c, 3)
    return c, ("High" if c >= 0.75 else "Medium" if c >= 0.5 else "Low")


# ------------------------------------------------------------------ main entry point
async def answer(question: str, profile: dict | None = None, history: list[dict] | None = None,
                 mode: str = "auto", user_id: str | None = None, request_id: str | None = None,
                 use_cache: bool = True, on_event: Callable[[dict], None] | None = None,
                 log: bool = True, summary: str | None = None, prefs: dict | None = None,
                 profile_agents: list[str] | None = None, search_extra: str | None = None,
                 workspace_id: str | None = None) -> dict:
    request_id = request_id or uuid.uuid4().hex
    t0 = time.time()
    timings: dict = {}
    events: list = []

    def emit(stage: str, detail: str = ""):
        if on_event:
            on_event({"type": "stage", "stage": stage, "detail": detail, "ms": int((time.time() - t0) * 1000)})

    question = question.strip()[: settings.max_question_chars]
    prefs = prefs or {}
    signals = injection_signals(question)
    if signals:                                   # guardrail: refuse attempts to change the rules
        res = _result(request_id, question, "en", GUARD_TEXT, {"agents": [], "reason": "blocked by guardrail"}, [], {},
                      None, "none", degraded=False, abstained=True, confidence=0.0, label="Blocked",
                      reasoning="The question tries to change the assistant's instructions (" + ", ".join(signals)
                                + "). StartupGauge only answers questions about startups from its documents.",
                      events=events, timings=timings, t0=t0, gold=None)
        res["route"] = "blocked"
        if log:
            _log(res, question, models.embed_texts_plain([question])[0], user_id, workspace_id=workspace_id)
        return res
    q_vec = await asyncio.to_thread(lambda: models.embed_texts_plain([question])[0])
    # the organization's own documents (only the asker's workspace; empty for everyone else)
    org_docs = await asyncio.to_thread(orgkb.has_documents, workspace_id)

    # 0. multi-route query routing: greetings, off-topic, live data and unlawful requests never reach the search
    qroute = None
    if settings.query_routing:
        ts = time.time()
        org_kb = await asyncio.to_thread(orgkb.similarity, workspace_id, q_vec) if org_docs else 0.0
        qroute = await asyncio.to_thread(classify_query, question, q_vec, bool(history), org_kb)
        timings["query_route_ms"] = int((time.time() - ts) * 1000)
        if qroute["route"] != "in_scope":
            emit("route", qroute["label"])
            lang = "ur" if URDU.search(question) or prefs.get("language") == "ur" else "en"
            res = _result(request_id, question, lang, route_reply(qroute["route"], lang),
                          {"agents": [], "query_route": qroute, "reason": qroute["reason"]}, [], {}, None, "none",
                          degraded=False, abstained=qroute["route"] != "greeting", confidence=1.0,
                          label=qroute["label"], reasoning=qroute["reason"], events=events, timings=timings, t0=t0,
                          gold=None)
            res["route"] = qroute["route"]
            res["suggestions"] = route_suggestions(qroute["route"])
            if log:
                _log(res, question, q_vec, user_id, workspace_id=workspace_id)
            return res

    # 1. compare with past questions and the test set --------------------------------
    gold, gold_sim = MEMORY.nearest_gold(q_vec)
    gold = gold if gold_sim >= settings.gold_match_similarity else None
    # an organization with its own documents never gets a shared cached answer: its files may answer better
    if use_cache and not profile and not history and mode != "offline" and not org_docs:
        log_id, sim = MEMORY.nearest_log(q_vec)
        if log_id and sim >= settings.cache_similarity:
            cached = _load_cached(log_id)
            if cached:
                emit("cache", f"answered before (similarity {sim:.2f})")
                cached.update({"request_id": request_id, "cached": {"from_id": log_id, "similarity": round(sim, 3)},
                               "timings": {"total_ms": int((time.time() - t0) * 1000)}})
                if log:
                    _log(cached, question, q_vec, user_id, cached_from=log_id, gold=gold, workspace_id=workspace_id)
                return cached

    # 2. language ---------------------------------------------------------------------
    language = "ur" if URDU.search(question) else "en"
    search_q = question
    llm_ok = mode != "offline" and bool(CHAIN.configured())
    if language == "ur" and llm_ok:
        emit("translate", "Urdu question: translating for search")
        try:
            sysm, usr = prompts.translate_to_english(question)
            r = await CHAIN.generate(sysm, usr)
            search_q = parse_json(r.text).get("english") or question
            events += r.events
        except Exception as e:  # noqa: BLE001
            events.append({"provider": "translate", "status": "error", "error": str(e)[:120]})
    if language == "ur" and search_q == question:
        offline_urdu = True                       # no AI model to translate: search by meaning only
    else:
        offline_urdu = False
    if prefs.get("language") == "ur":
        language = "ur"
    # the profile words help FIND candidates; the reranker judges them against the question itself,
    # otherwise the extra words lower every score and good answers are refused
    search_en = search_q
    rerank_q = expand(_search_query(search_q, None, history))
    search_q = expand(_search_query(search_q, profile, history, search_extra))

    # 3. route ------------------------------------------------------------------------
    emit("route", "choosing specialist agents")
    ts = time.time()
    routing = await asyncio.to_thread(route, rerank_q, profile_agents if _personal(question) or not history else None)
    if history and rerank_q != expand(search_en):
        # follow-up question: the new words may point to a different specialist ("what about importing?")
        own = (await asyncio.to_thread(route, expand(search_en)))["agents"][0]
        if own not in routing["agents"]:
            routing["agents"] = routing["agents"][: settings.router_max_agents - 1] + [own]
            routing["reason"] += f"; follow-up question, so {agent_of(own).name} is consulted too"
    timings["route_ms"] = int((time.time() - ts) * 1000)
    if qroute:
        routing["query_route"] = qroute

    # 4. each specialist retrieves from its OWN index, in parallel ---------------------
    emit("retrieve", ", ".join(agent_of(a).name for a in routing["agents"] + (["org"] if org_docs else [])))
    ts = time.time()
    jobs = [asyncio.to_thread(retrieve, search_q, [a], None, rerank_q, None, offline_urdu) for a in routing["agents"]]
    if org_docs:                                  # the organization's own documents are searched for every question
        jobs.append(asyncio.to_thread(orgkb.search, workspace_id, search_q, rerank_q, offline_urdu))
    found = await asyncio.gather(*jobs)
    keys = routing["agents"] + (["org"] if org_docs else [])
    per_agent = {a: {"passages": ps, "timing": rt} for a, (ps, rt) in zip(keys, found)}
    timings["retrieve_ms"] = int((time.time() - ts) * 1000)

    # 5. evidence gate --------------------------------------------------------------
    best = {a: (v["passages"][0]["rerank"] if v["passages"] else -99.0) for a, v in per_agent.items()}
    active = [a for a in keys if best[a] >= settings.abstain_rerank_logit]
    if "org" in active and best["org"] >= max(best[a] for a in active):
        active = ["org"] + [a for a in active if a != "org"]     # the organization's own file answers best: it leads
    if org_docs:
        routing["org_documents"] = {"best": round(best["org"], 3), "used": "org" in active}
    unknown = _unknown_name(question)
    if unknown and org_docs and await asyncio.to_thread(orgkb.mentions, workspace_id, unknown):
        unknown = None                            # the name is in the organization's own documents
    if unknown and max(best.values(), default=-99) < 3.0:
        # "who is Babar Azam?": the name appears in none of our documents, so a near match
        # (here "Quaid-e-Azam") must not be passed off as an answer
        active = []
        routing["fallback"] = f"'{unknown}' does not appear in any document"
    if not active and not unknown:
        # last chance: the router may have picked the wrong area -> search everything
        emit("retrieve", "no strong evidence; searching all documents")
        passages, rt = await asyncio.to_thread(retrieve, search_q, None, None, rerank_q, None, offline_urdu)
        if passages and passages[0]["rerank"] >= settings.abstain_rerank_logit:
            dom = passages[0]["domain"]
            per_agent = {**{k: v for k, v in per_agent.items() if k == "org"},
                         dom: {"passages": [p for p in passages if p["domain"] == dom] or passages, "timing": rt}}
            routing["agents"], routing["fallback"] = [dom], "router widened to all documents"
            active = [dom]
            best = {dom: per_agent[dom]["passages"][0]["rerank"]}
    if not active:
        near = []
        for v in per_agent.values():
            near += v["passages"][:3]
        near = _closest_titles(sorted(near, key=lambda p: -p["rerank"]))
        nf_text = NOT_FOUND_TEXT + (("\n\nThe closest documents I have are: " + "; ".join(near)
                                     + ". If your question is about one of these, ask about it directly.") if near else "")
        result = _result(request_id, question, language, nf_text, routing, [], {}, None, "none",
                         degraded=False, abstained=True, confidence=0.0, label="Not found",
                         reasoning=f"The best passage scored {max(best.values()):.1f}, below the evidence threshold "
                                   f"({settings.abstain_rerank_logit}), so no answer was generated.",
                         events=events, timings=timings, t0=t0, gold=gold)
        if log:
            _log(result, question, q_vec, user_id, gold=gold, personal=bool(profile or history or org_docs),
                 workspace_id=workspace_id)
        return result

    # global numbering across agents: agent A -> [1..6], agent B -> [7..12]
    all_passages, offsets = [], {}
    for a in active:
        offsets[a] = len(all_passages) + 1
        all_passages += per_agent[a]["passages"]
    top_logit = max(best[a] for a in active)

    # 6. specialists draft ----------------------------------------------------------
    drafts, provider, model, degraded = [], "offline", "extractive", False
    if llm_ok:
        emit("generate", "specialist agents are writing")
        ts = time.time()

        async def run(a):
            sysm, usr = prompts.specialist(agent_of(a), question, per_agent[a]["passages"], offsets[a], profile,
                                           history, summary, prefs.get("answer_length", "normal"))
            r = await CHAIN.generate(sysm, usr)
            d = parse_json(r.text)
            d.update({"agent": a, "agent_name": agent_of(a).name, "provider": r.provider, "model": r.model})
            return d, r.events

        outs = await asyncio.gather(*(run(a) for a in active), return_exceptions=True)
        for o in outs:
            if isinstance(o, AllProvidersFailed):
                events += o.events
            elif isinstance(o, Exception):
                events.append({"provider": "parse", "status": "error", "error": f"{type(o).__name__}: {str(o)[:120]}"})
            else:
                drafts.append(o[0])
                events += o[1]
        timings["generate_ms"] = int((time.time() - ts) * 1000)
        if drafts:
            provider, model = drafts[0]["provider"], drafts[0]["model"]

    extractive = not drafts
    if not drafts:
        degraded = llm_ok              # an AI model was expected but none answered
        emit("generate", "offline answer from exact passages")
        ex = await asyncio.to_thread(extractive_answer, _search_query(search_en, None, history), all_passages)
        ex.update({"agent": active[0], "agent_name": agent_of(active[0]).name})
        drafts = [ex]

    final = drafts[0]
    useful = [d for d in drafts if not d.get("not_found")]
    if len(useful) > 1:
        emit("synthesize", "merging the specialists' answers")
        try:
            sysm, usr = prompts.synthesizer(question, useful, all_passages, profile)
            r = await CHAIN.generate(sysm, usr)
            final = parse_json(r.text)
            events += r.events
        except Exception as e:  # noqa: BLE001
            events.append({"provider": "synthesizer", "status": "error", "error": str(e)[:120]})
            final = {"answer": "\n\n".join(f"**{d['agent_name']}:** {d['answer']}" for d in useful),
                     "used_passages": sorted({p for d in useful for p in d.get("used_passages", [])}),
                     "not_found": False, "reasoning": " ".join(d.get("reasoning", "") for d in useful)}
    elif useful:
        final = useful[0]

    text = clean_output(str(final.get("answer", "")).strip())
    if "Rules you must follow" in text or "<passage" in text:     # output guardrail: never leak the prompt
        text, final["not_found"] = NOT_FOUND_TEXT, True
    not_found = bool(final.get("not_found")) and not _CIT.search(text)
    if not text:
        text, not_found = NOT_FOUND_TEXT, True

    # 7. verify ---------------------------------------------------------------------
    emit("verify", "checking every sentence against the sources")
    ts = time.time()
    ver = await asyncio.to_thread(verify_local, text, all_passages, search_en,
                                  " ; ".join(str(v) for v in (profile or {}).values()))
    judge_name = None
    if llm_ok and not degraded and not not_found and len(CHAIN.configured()) > 1:
        sents = [r["sentence"] for r in ver["sentences"] if not r.get("meta")]
        if sents:
            try:
                sysm, usr = prompts.judge(question, sents, all_passages)
                r = await CHAIN.generate(sysm, usr, avoid=provider)         # a different model checks
                ver = apply_llm_verdicts(ver, parse_json(r.text).get("verdicts", []), f"{r.provider}/{r.model}")
                judge_name = r.provider
                events += [dict(e, role="judge") for e in r.events]
            except Exception as e:  # noqa: BLE001
                events.append({"provider": "judge", "status": "error", "error": str(e)[:120]})
    # a number that is not in its source is never shown: the sentence is taken out, and if nothing cited is left
    # (or the sentence cannot be cut out cleanly) the whole answer is withheld. Extracts are exact quotes.
    withheld: list[str] = []
    if not extractive and not not_found and not ver["numbers_ok"]:
        wrong = sum(1 for r in ver["sentences"] if not r["numbers_ok"])
        text, withheld = withhold_wrong_numbers(text, ver)
        if len(withheld) < wrong or not _CIT.search(text):
            text, not_found = (WITHHELD_TEXT_UR if language == "ur" else WITHHELD_TEXT), True
            withheld = [r["sentence"] for r in ver["sentences"] if not r["numbers_ok"]]
    timings["verify_ms"] = int((time.time() - ts) * 1000)

    if not_found:
        conf, label = round(1 - _sigmoid(top_logit / 2), 3), "Not found"
    else:
        conf, label = _confidence(top_logit, ver, degraded)
        if extractive:
            # exact extracts always "match" their source, so the verifier cannot vouch for them:
            # confidence comes from the search score only and never shows as High
            conf = round(min(_sigmoid(top_logit / 2), 0.7), 3)
            label = "Medium" if conf >= 0.5 else "Low"

    used = set(int(x) for x in final.get("used_passages", []) if str(x).isdigit()) | \
        {int(c) for c in _CIT.findall(text)}
    if not not_found and TIME_WORDS.search(question):
        cited = _closest_titles([all_passages[i - 1] for i in sorted(used) if 0 < i <= len(all_passages)] or all_passages)
        text += ("\n\n*Up to date? This answer comes from: " + "; ".join(cited) + ". Rates and rules change, so "
                 "confirm the current version on the regulator's official website (for example FBR or SECP) before acting.*")
    result = _result(request_id, question, language, text, routing, per_agent, ver, judge_name,
                     provider, degraded=degraded, abstained=not_found, confidence=conf, label=label,
                     reasoning=str(final.get("reasoning", "")), events=events, timings=timings, t0=t0,
                     gold=gold, passages=all_passages, used=used, model=model, drafts=drafts, active=active)
    result["withheld"] = len(withheld)
    if log:
        # an answer given inside an organization with its own documents is never reused for anyone else,
        # even if it cites only shared passages (its trace still describes that organization's search)
        _log(result, question, q_vec, user_id, gold=gold, personal=bool(profile or history or org_docs),
             workspace_id=workspace_id)
    return result


def _result(request_id, question, language, text, routing, per_agent, ver, judge, provider, *, degraded,
            abstained, confidence, label, reasoning, events, timings, t0, gold, passages=None, used=None,
            model=None, drafts=None, active=None) -> dict:
    passages = passages or []
    used = used or set()
    timings["total_ms"] = int((time.time() - t0) * 1000)
    srcs = []
    for i, p in enumerate(passages, start=1):
        srcs.append({"n": i, "used": i in used, "doc_id": p["doc_id"], "title": p["title"], "domain": p["domain"],
                     "section": p["section"], "page_start": p["page_start"], "page_end": p["page_end"],
                     "text": clean_output(p["text"]), "rerank": p["rerank"], "dense_rank": p["dense_rank"],
                     "bm25_rank": p["bm25_rank"], "dense_sim": p["dense_sim"],
                     **({"file_id": p["file_id"]} if p.get("file_id") else {})})
    live = None
    if gold and not abstained:
        live = {"gold_id": gold["id"], "gold_question": gold["question"],
                "key_fact_score": key_fact_score(text, gold.get("key_facts", []))}
    return {
        "request_id": request_id, "question": question, "language": language,
        "answer": text, "not_found": abstained, "confidence": confidence, "confidence_label": label,
        "degraded": degraded, "provider": provider, "model": model,
        "agents": [{"key": a, "name": agent_of(a).name} for a in (active or routing.get("agents", []))],
        "why": {
            "summary": reasoning,
            "routing": routing,
            "drafts": [{"agent": d.get("agent_name"), "provider": d.get("provider", "offline"),
                        "not_found": d.get("not_found", False)} for d in (drafts or [])],
            "verification": ver or {},
            "judge": judge,
            "llm_events": events,
        },
        "sources": srcs,
        "timings": timings,
        "test_set_match": live,
        "cached": None,
        "corpus_version": INDEX.version,
        "route": "in_scope",
        "suggestions": [],
    }


def _load_cached(log_id: int) -> dict | None:
    with db.engine().connect() as c:
        r = c.execute(select(db.query_log.c.trace).where(db.query_log.c.id == log_id)).first()
    if not r or not r.trace:
        return None
    return dict(r.trace)


def _log(result: dict, question: str, q_vec, user_id, cached_from=None, gold=None, personal=False,
         workspace_id: str | None = None) -> None:
    try:
        rec = {
            "request_id": result["request_id"], "created_at": db.now(), "user_id": user_id,
            "question": question, "language": result["language"], "answer": result["answer"],
            "confidence": result["confidence"], "confidence_label": result["confidence_label"],
            "agents": [a["key"] for a in result["agents"]], "provider": result["provider"],
            "degraded": result["degraded"], "abstained": result["not_found"],
            "citations": [s["n"] for s in result["sources"] if s["used"]],
            "trace": result, "latency_ms": result["timings"].get("total_ms"),
            "cached_from": cached_from, "corpus_version": INDEX.version,
            "gold_id": (result.get("test_set_match") or {}).get("gold_id"),
            "live_score": (result.get("test_set_match") or {}).get("key_fact_score"),
            "q_embedding": np.asarray(q_vec, dtype=np.float32).tobytes(),
            "personalised": personal,
            "workspace_id": workspace_id, "route": result.get("route") or "in_scope",
        }
        with db.engine().begin() as c:
            new_id = c.execute(insert(db.query_log).values(**rec)).inserted_primary_key[0]
        result["log_id"] = new_id
        if (cached_from is None and not personal and not result["not_found"] and not result["degraded"]
                and result.get("route", "in_scope") == "in_scope"
                and result["confidence"] >= 0.6):
            MEMORY.add(new_id, np.asarray(q_vec, dtype=np.float32))
    except Exception as e:  # noqa: BLE001  - logging must never break answering
        print("log error:", e)


def profile_hash(profile: dict | None) -> str:
    return hashlib.sha1(json.dumps(profile or {}, sort_keys=True).encode()).hexdigest()[:8]
