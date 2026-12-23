"""The multi-agent RAG pipeline, in the order it runs. Each stage is one function; `answer` calls them one after another.

  screen      attempts to change the rules, greetings, off-topic, live data, unlawful requests, questions about the library
  recall      answered before by anyone, for the same documents? -> the saved answer
  understand  language, follow-ups made readable on their own, two questions in one message
  search      the router nudges, all documents are ranked once, the evidence picks the specialists (agents/evidence.py);
              a named section is opened directly (agents/lookup.py); weak evidence is searched again in other words
  write       the specialists draft from their passages, drafts are merged (agents/drafting.py); offline: exact extracts
  verify      citations, support and numbers are checked; what fails goes back to the writer once; a sentence whose number
              is not in its source is never shown
  finish      confidence, related questions, the log

Every stage works without an AI model. The state of one question lives in a `Turn` (agents/result.py).
"""
from __future__ import annotations

import asyncio
import re
import uuid
from typing import Callable

from .. import orgkb
from ..background import arrived, heavy
from ..config import settings
from ..llm import prompts
from ..llm.providers import CHAIN, parse_json
from ..retrieval import models
from ..retrieval.expand import expand
from ..retrieval.index import INDEX
from ..retrieval.multiquery import split_question
from ..security import injection_signals
from . import drafting, evidence, library, lookup, memory
from .memory import MEMORY
from .query_router import classify as classify_query, reply as route_reply, suggestions as route_suggestions
from .registry import agent_of
from .related import related as related_questions
from .result import Turn, build, confidence, evidence_strength, label_for
from .router import route
from .verifier import withhold_wrong_numbers
from .wording import (BROAD, CITATION, GUARD_TEXT, NOT_FOUND_TEXT, TIME_WORDS, URDU, WITHHELD_TEXT, WITHHELD_TEXT_UR, clean_output,
                      closest_titles, key_fact_score)

__all__ = ["MEMORY", "NOT_FOUND_TEXT", "URDU", "answer", "clean_output", "key_fact_score", "screen"]

_WHO = re.compile(r"\b(who|whom|whose)\b|\bwho's\b", re.I)
_POINTS_BACK = re.compile(r"\b(it|its|this|that|they|them|their|those|these|there|same|above|previous|else)\b|^(and|what about|how about|why|also)\b", re.I)


async def answer(question: str, profile: dict | None = None, history: list[dict] | None = None, mode: str = "auto",
                 user_id: str | None = None, request_id: str | None = None, use_cache: bool = True,
                 on_event: Callable[[dict], None] | None = None, log: bool = True, summary: str | None = None,
                 prefs: dict | None = None, profile_agents: list[str] | None = None, search_extra: str | None = None,
                 workspace_id: str | None = None, judge: bool = True, related: bool = True) -> dict:
    """judge=False and related=False: used by deep research, which calls this once per sub-question."""
    t = Turn(question.strip()[: settings.max_question_chars], request_id or uuid.uuid4().hex, mode, user_id, workspace_id, profile,
             profile_agents, search_extra, history, summary, prefs or {}, log, on_event)
    arrived.set(t.started)
    done = await screen(t) or (await recall(t) if use_cache else None)
    if done:
        return done
    await understand(t)
    team = await search(t)
    if team is None:
        return _not_found(t)
    team, draft = await write(t, team)
    return await verify_and_finish(t, team, draft, judge, related)


# ------------------------------------------------------------------ before the search
async def screen(t: Turn) -> dict | None:
    """Everything decided BEFORE any search. A finished reply, or None when the question goes on to the specialists."""
    def reply(text: str, why: str, route_name: str, label: str, refused: bool, sure: float = 1.0, tips: list[str] | None = None) -> dict:
        t.routing["agents"] = []
        res = build(t, text, label=label, confidence=sure, not_found=refused, reasoning=why, route=route_name, suggestions=tips or [])
        if t.log:
            memory.record(res, t.question, t.q_vec, t.user_id, workspace_id=t.workspace_id)
        return res

    at = t.elapsed()
    t.q_vec = await asyncio.to_thread(lambda: models.embed_texts_plain([t.question])[0])
    signals = injection_signals(t.question)
    if signals:                                   # guardrail: refuse attempts to change the rules
        t.routing["reason"] = "blocked by guardrail"
        return reply(GUARD_TEXT, "The question tries to change the assistant's instructions (" + ", ".join(signals)
                     + "). StartupGauge only answers questions about startups from its documents.", "blocked", "Blocked", True, 0.0)
    t.has_org_docs = await asyncio.to_thread(orgkb.has_documents, t.workspace_id)
    t.language = "ur" if URDU.search(t.question) or t.prefs.get("language") == "ur" else "en"
    if library.is_about_library(t.question):
        t.routing["reason"] = "a question about the library itself"
        return reply(library.answer(t.question), "This is the list of documents StartupGauge reads.", "library", "Library", False)
    if settings.query_routing:
        near = await asyncio.to_thread(orgkb.similarity, t.workspace_id, t.q_vec) if t.has_org_docs else 0.0
        kind = await asyncio.to_thread(classify_query, t.question, t.q_vec, bool(t.history), near)
        t.routing["query_route"] = kind
        t.timings["query_route_ms"] = t.elapsed() - at
        if kind["route"] != "in_scope":
            t.emit("route", kind["label"])
            t.routing["reason"] = kind["reason"]
            return reply(route_reply(kind["route"], t.language), kind["reason"], kind["route"], kind["label"],
                         kind["route"] != "greeting", tips=route_suggestions(kind["route"]))
    return None


async def recall(t: Turn) -> dict | None:
    """The same question was answered before from the same documents. Never used when the answer depends on who asks."""
    if t.personal or t.mode == "offline":
        return None
    log_id, sim = MEMORY.nearest_log(t.q_vec)
    saved = memory.load_answer(log_id) if log_id and sim >= settings.cache_similarity else None
    if not saved:
        return None
    t.emit("cache", f"answered before (similarity {sim:.2f})")
    saved.update(request_id=t.request_id, cached={"from_id": log_id, "similarity": round(sim, 3)}, timings={"total_ms": t.elapsed()})
    if t.log:
        memory.record(saved, t.question, t.q_vec, t.user_id, cached_from=log_id, workspace_id=t.workspace_id)
    return saved


def _is_follow_up(t: Turn) -> bool:
    return bool(t.history) and (len(t.question.split()) <= 7 or bool(_POINTS_BACK.search(t.question)))


def _last_question(t: Turn) -> str:
    return next((h["content"] for h in reversed(t.history or []) if h.get("role") == "user"), "")


async def understand(t: Turn) -> None:
    """What is being asked, in English and readable on its own. Without an AI model a follow-up is searched together with the
    question before it, and Urdu is matched by meaning only."""
    t.use_ai = t.mode != "offline" and bool(CHAIN.configured())
    gold, sim = MEMORY.nearest_gold(t.q_vec)
    t.gold = gold if sim >= settings.gold_match_similarity else None
    t.standalone = t.question
    urdu, follow_up = bool(URDU.search(t.question)), _is_follow_up(t)
    if t.use_ai and (urdu or follow_up):
        t.emit("translate" if urdu else "understand", "Urdu question: translating for search" if urdu else "reading it with the conversation")
        try:
            r = await CHAIN.generate(*prompts.standalone(t.question, t.history if follow_up else None))
            t.events += [dict(e, role="understand") for e in r.events]
            t.standalone = str(parse_json(r.text).get("question") or t.question)[: settings.max_question_chars]
        except Exception as e:  # noqa: BLE001
            t.failed("understand", e)
    t.meaning_only = urdu and bool(URDU.search(t.standalone))
    if follow_up and t.standalone == t.question:
        t.standalone = f"{_last_question(t)} {t.question}".strip()
        t.parts = [t.question]
    else:
        t.parts = split_question(t.standalone) if settings.split_questions else [t.standalone]


# ------------------------------------------------------------------ search
def _asks_about_self(q: str) -> bool:
    return bool(re.search(r"\b(i|me|my|we|our|us)\b", q.lower()))


def _unknown_name(question: str) -> str | None:
    """For questions about a person ("who is ..."), the first name-like word that occurs in no document at all.
    Such a question cannot be answered from the knowledge base."""
    if not _WHO.search(question) or not INDEX.all or not INDEX.all.bm25:
        return None
    from ..retrieval.bm25 import tokenize
    stop = {"who", "whom", "whose", "is", "was", "are", "were", "the", "a", "an", "of", "in", "and", "did", "does",
            "current", "pakistan", "pakistani", "won", "which", "what"}
    return next((w for w in tokenize(question) if len(w) >= 3 and w not in stop and w.isalpha() and w not in INDEX.all.bm25.idf), None)


async def search(t: Turn) -> drafting.Team | None:
    """The team that answers, with its passages. None when the documents hold nothing relevant enough."""
    judged = expand(t.standalone)
    # the profile words help FIND candidates; the reranker judges them against the question itself,
    # otherwise the extra words lower every score and good answers are refused
    query = judged
    if t.profile and _asks_about_self(t.question):
        query = expand(f"{t.standalone} " + (t.search_extra or " ".join(str(v) for v in t.profile.values() if isinstance(v, str))[:300]))
    t.emit("route", "choosing specialist agents")
    at = t.elapsed()
    t.routing.update(await asyncio.to_thread(route, judged, t.profile_agents if _asks_about_self(t.question) or not t.history else None))
    t.routing["suggested"] = list(t.routing["agents"])
    t.timings["route_ms"] = t.elapsed() - at

    t.emit("retrieve", f"{len(t.parts)} parts" if len(t.parts) > 1 else "")
    at = t.elapsed()
    org = heavy(orgkb.search, t.workspace_id, query, judged, t.meaning_only) if t.has_org_docs else asyncio.sleep(0)
    if len(t.parts) > 1:                          # two questions in one message: every part is searched on its own
        (t.passages, agents, t.missing_parts), found = await asyncio.gather(
            evidence.find_parts(t.parts, settings.top_k_final + 2, t.meaning_only), org)
        t.routing["parts"], t.routing["agents"] = t.parts, agents or t.routing["agents"]
    else:
        (t.passages, _), found = await asyncio.gather(
            heavy(evidence.find, query, judged, t.routing["agents"], None, t.meaning_only), org)
    t.org_passages = found[0] if found else []
    await _open_section(t)
    await _gate(t)
    if len(t.parts) == 1 and evidence.top_score(t.passages) >= settings.abstain_rerank_logit and not t.meaning_only:
        t.passages = t.passages + await asyncio.to_thread(lookup.follow_pointers, judged, t.passages)
    t.timings["retrieve_ms"] = t.elapsed() - at
    return _team(t)


async def _open_section(t: Turn) -> None:
    """A question that names a section gets that section itself, ahead of everything the search found."""
    if len(t.parts) > 1:
        return
    got = await asyncio.to_thread(lookup.look_up, t.standalone, _last_question(t))
    if not got:
        return
    if "missing" in got:
        t.note = got["missing"]
        return
    t.steps.append("section")
    t.routing["section"] = got["section"]
    have = {p["idx"] for p in got["passages"]}
    t.passages = (got["passages"] + [p for p in t.passages if p["idx"] not in have])[: settings.top_k_final]


async def _gate(t: Turn) -> None:
    """Is the evidence good enough? A name nobody has heard of ends the search; weak evidence starts a second one."""
    best, best_org = evidence.top_score(t.passages), evidence.top_score(t.org_passages)
    unknown = _unknown_name(t.standalone)
    if unknown and t.has_org_docs and await asyncio.to_thread(orgkb.mentions, t.workspace_id, unknown):
        unknown = None                            # the name is in the organization's own documents
    if unknown and max(best, best_org) < 3.0:
        # "who is Babar Azam?": the name appears in none of our documents, so a near match
        # (here "Quaid-e-Azam") must not be passed off as an answer
        t.passages, t.org_passages = [], []
        t.routing["fallback"] = f"'{unknown}' does not appear in any document"
    elif settings.escalation and len(t.parts) == 1 and max(best, best_org) < settings.escalate_below_logit:
        await _escalate(t, t.use_ai and not t.meaning_only)
    elif settings.escalation and t.missing_parts and t.use_ai and not t.meaning_only:
        await _escalate_parts(t)


async def _reworded(t: Turn, question: str, first: list[dict], agents: list[str]) -> tuple[list[dict], list[str]] | None:
    try:
        r = await CHAIN.generate(*prompts.rewrite_queries(question))
        d = parse_json(r.text)
        t.events += [dict(e, role="rewrite") for e in r.events]
        words = [str(w)[:300] for w in d.get("wordings", []) if str(w).strip()][:2]
        return await evidence.find_reworded(words, str(d.get("passage", ""))[:600], first, agents, settings.top_k_final), words
    except Exception as e:  # noqa: BLE001
        t.failed("rewrite", e)
        return None


async def _escalate_parts(t: Turn) -> None:
    """The same for the parts of a message that found nothing. At most two, so one message cannot use up the AI limit."""
    t.emit("escalate", "searching again with other wordings")
    for q in t.missing_parts[:2]:
        got = await _reworded(t, q, [], (await asyncio.to_thread(route, expand(q)))["agents"])
        if got and evidence.top_score(got[0]) >= settings.escalate_below_logit:
            t.missing_parts = [m for m in t.missing_parts if m != q]
            have = {p["idx"] for p in t.passages}
            t.passages += [dict(p, part=q) for p in got[0][:3] if p["idx"] not in have]
            t.routing["agents"] = list(dict.fromkeys([*t.routing["agents"], *evidence.assign(got[0], t.routing["agents"])]))
    t.steps.append("reworded")


async def _escalate(t: Turn, with_ai: bool) -> bool:
    """KNOWLEDGE ESCALATION: the search found only weak evidence, so try harder before saying "not found".
      with an AI model : two other wordings and one imagined passage are searched as well (RAG-Fusion + HyDE)
      without          : the keyword index is searched next to the meaning search
    The new passages count only if they are clearly relevant, so an off-topic question is still refused.
    True when the passages changed."""
    agents = t.routing["agents"]
    if with_ai:
        t.emit("escalate", "searching again with other wordings")
        got = await _reworded(t, t.standalone, t.passages, agents)
        if not got:
            return False
        found, words = got
        t.steps.append("reworded")
        t.routing["rewordings"] = words
    else:
        t.emit("escalate", "searching by keywords too")
        found, _ = await heavy(evidence.find, expand(t.standalone), None, agents, None, t.meaning_only, True)
        t.steps.append("keywords")
    before, after = evidence.top_score(t.passages), evidence.top_score(found)
    if after < before or (before < settings.abstain_rerank_logit and after < settings.escalate_below_logit):
        return False
    changed = {p["idx"] for p in found} != {p["idx"] for p in t.passages}
    t.passages = found
    return changed


def _team(t: Turn) -> drafting.Team | None:
    """Which agents answer, with which passages. Weak evidence gives nobody anything to answer from."""
    enough = settings.abstain_rerank_logit
    groups = evidence.assign(t.passages, t.routing["agents"]) if evidence.top_score(t.passages) >= enough else {}
    if len(t.parts) > 1 and groups:               # one writer sees the passages of every part, so no part is dropped
        groups = {next(iter(groups)): t.passages}
    org = evidence.top_score(t.org_passages)
    if t.has_org_docs:
        t.routing["org_documents"] = {"best": round(org, 3), "used": org >= enough}
    if org >= enough:                             # the organization's own file leads when it answers best
        own = {"org": t.org_passages}
        groups = own | groups if org >= max((evidence.top_score(ps) for ps in groups.values()), default=-99.0) else groups | own
    return drafting.Team.of(groups, with_context=t.use_ai) if groups else None


def warm_up() -> None:
    """Everything the first question would otherwise wait for."""
    MEMORY.load()
    classify_query("How do I register a company?")
    route("How do I register a company?")
    related_questions(models.embed_texts_plain(["How do I register a company?"])[0], [])


def _closest(t: Turn) -> list[dict]:
    """Not an answer, but a place to start reading: the nearest page of each of the three nearest documents."""
    near = list({p["doc_id"]: p for p in sorted(t.passages + t.org_passages, key=lambda p: p["rerank"])}.values())[::-1][:3]
    return [{k: p.get(k) for k in ("doc_id", "title", "section", "page_start", "page_end", "file_id")} for p in near]


def _not_found(t: Turn) -> dict:
    text = (t.note + " " if t.note else "") + NOT_FOUND_TEXT
    best = max(evidence.top_score(t.passages), evidence.top_score(t.org_passages))
    result = build(t, text, label="Not found", confidence=0.0, not_found=True,
                   reasoning=f"The best passage scored {best:.1f}, below the evidence threshold ({settings.abstain_rerank_logit}), "
                             "so no answer was generated.",
                   closest=_closest(t))
    if t.log:
        memory.record(result, t.question, t.q_vec, t.user_id, personal=t.personal, workspace_id=t.workspace_id)
    return result


# ------------------------------------------------------------------ write, verify, finish
async def write(t: Turn, team: drafting.Team) -> tuple[drafting.Team, drafting.Draft]:
    drafts: list[dict] = []
    if t.use_ai:
        t.emit("generate", ", ".join(agent_of(a).name for a in team.agents))
        at = t.elapsed()
        drafts = await drafting.specialists(t, team)
        tried = {"reworded", "section"} & set(t.steps)
        if drafting.only_missing(drafts) and settings.escalation and not tried and len(t.parts) == 1 and not t.meaning_only and t.has_time():
            if await _escalate(t, True):          # the specialists say the answer is not in their passages: look again, once
                team = _team(t) or team
                drafts = await drafting.specialists(t, team) or drafts
        t.timings["generate_ms"] = t.elapsed() - at
    if drafts:
        return team, await drafting.merge(t, team, drafts)
    t.emit("generate", "offline answer from exact passages")
    return team, await heavy(drafting.extract, t, team, t.standalone)


async def verify_and_finish(t: Turn, team: drafting.Team, d: drafting.Draft, judge: bool, related: bool) -> dict:
    t.emit("verify", "checking every sentence against the sources")
    at = t.elapsed()
    ver, judged_by = await drafting.check(t, team, d, judge)
    better = await drafting.repair(t, team, d, ver) if t.has_time() else None
    if better:
        (d, ver), judged_by = better, None        # the second model judged the first version, not this one
    # a number that is not in its source is never shown: the sentence is taken out, and if nothing cited is left
    # (or the sentence cannot be cut out cleanly) the whole answer is withheld. Extracts are exact quotes.
    withheld: list[str] = []
    if not d.extractive and not d.not_found and not ver["numbers_ok"]:
        wrong = [r["sentence"] for r in ver["sentences"] if not r["numbers_ok"]]
        d.text, withheld = withhold_wrong_numbers(d.text, ver)
        if len(withheld) < len(wrong) or not CITATION.search(d.text):
            d.text, d.not_found, withheld = (WITHHELD_TEXT_UR if t.language == "ur" else WITHHELD_TEXT), True, wrong
    t.timings["verify_ms"] = t.elapsed() - at

    degraded = t.use_ai and d.extractive           # an AI model was expected but none answered
    sure, label = _how_sure(team, d, ver, degraded)
    if t.note and t.note not in d.text:
        d.text = f"{t.note}\n\n{d.text}"
    if not d.not_found and TIME_WORDS.search(t.question):
        cited = closest_titles([team.passages[i - 1] for i in sorted(d.used) if 0 < i <= len(team.passages)] or team.passages)
        d.text += ("\n\n*Up to date? This answer comes from: " + "; ".join(cited) + ". Rates and rules change, so "
                   "confirm the current version on the regulator's official website (for example FBR or SECP) before acting.*")
    # one writer answers a message with several questions, but every specialist whose documents were used is shown
    agents = list(dict.fromkeys(team.agents + (t.routing["agents"] if len(t.parts) > 1 else [])))
    result = build(t, d.text, label=label, confidence=sure, not_found=d.not_found, reasoning=d.reasoning, passages=team.passages, used=d.used,
                   ver=ver, judge=judged_by, provider=d.provider, model=d.model, degraded=degraded, drafts=d.drafts, agents=agents,
                   withheld=len(withheld), calculations=[c.public() for c in d.sums], clarify=None if d.not_found else d.clarify,
                   partial=d.partial, repaired=bool(better), closest=_closest(t) if d.not_found else [], broad=t.use_ai and bool(BROAD.search(t.question)), **({"parts": t.parts} if len(t.parts) > 1 else {}))
    if related and t.language == "en" and not d.not_found:
        asked = [t.question, *(t.parts if len(t.parts) > 1 else [])] + [h["content"] for h in t.history or [] if h.get("role") == "user"]
        result["related"] = await asyncio.to_thread(related_questions, t.q_vec, asked)
    if t.log:
        memory.record(result, t.question, t.q_vec, t.user_id, personal=t.personal, workspace_id=t.workspace_id)
    return result


def _how_sure(team: drafting.Team, d: drafting.Draft, ver: dict, degraded: bool) -> tuple[float, str]:
    if d.not_found:
        return round(1 - evidence_strength(team.passages), 3), "Not found"
    if d.extractive:
        # exact extracts always "match" their source, so the fact check cannot vouch for them:
        # confidence comes from the search only and never shows as High
        c = round(min(evidence_strength(team.passages), 0.7), 3)
        return c, "Medium" if c >= 0.5 else "Low"
    c = confidence(team.passages, ver, degraded)
    return (min(c, 0.5), "Partly answered") if d.partial else (c, label_for(c))