"""WRITERS AND CRITICS: from passages to a checked answer.

  draft()    every specialist on the team writes from its own passages, at the same time; two drafts are merged into one
  extract()  no AI model: exact sentences from the best passages
  check()    citations, support and numbers; a second model as judge when one is available
  repair()   the critic hands the writer the exact sentences that failed, once; the new version is kept only if it is better
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

from ..config import settings
from ..llm import prompts
from ..llm.providers import CHAIN, AllProvidersFailed, parse_json
from ..retrieval.parent import with_parents
from .calculator import Calculation, fill_in
from .extractive import extractive_answer
from .registry import agent_of
from .result import Turn
from .verifier import apply_llm_verdicts, is_meta, split_sentences, verify_local
from .wording import CITATION, NOT_FOUND_TEXT, clean_output


@dataclass
class Team:
    """Who answers, and from which passages. Passages are numbered once across the whole team: [1..4], [5..6]."""
    agents: list[str]
    passages: list[dict]
    first: dict[str, int]
    counts: dict[str, int]
    best: float

    @classmethod
    def of(cls, groups: dict[str, list[dict]], with_context: bool) -> "Team":
        passages, first, counts = [], {}, {}
        for a, ps in groups.items():
            first[a], counts[a] = len(passages) + 1, len(ps)
            passages += with_parents(ps) if with_context else ps
        return cls(list(groups), passages, first, counts, max(p["rerank"] for ps in groups.values() for p in ps))

    def mine(self, agent: str) -> list[dict]:
        a = self.first[agent] - 1
        return self.passages[a: a + self.counts[agent]]


@dataclass
class Draft:
    text: str
    not_found: bool = False
    partial: bool = False                      # some of the question is answered, some is not in the documents
    reasoning: str = ""
    used: set[int] = field(default_factory=set)
    clarify: dict | None = None
    sums: list[Calculation] = field(default_factory=list)
    provider: str = "offline"
    model: str | None = "extractive"
    extractive: bool = False
    drafts: list[dict] = field(default_factory=list)


def _clarify(d: dict) -> dict | None:
    c = d.get("clarify")
    if not isinstance(c, dict) or not str(c.get("question", "")).strip():
        return None
    options = [str(o).strip()[:80] for o in (c.get("options") if isinstance(c.get("options"), list) else []) if str(o).strip()][:4]
    return {"question": clean_output(str(c["question"]))[:200], "options": options} if len(options) >= 2 else None


def _read(d: dict, t: Turn, **extra) -> Draft:
    """An AI reply -> a draft in house style, with its sums worked out."""
    text, sums = fill_in(clean_output(str(d.get("answer", "")).strip()))
    if not text or "Rules you must follow" in text or "<passage" in text:         # output guardrail: never leak the prompt
        return Draft(NOT_FOUND_TEXT, True, **extra)
    cited = {int(c) for c in CITATION.findall(text)}
    nothing = bool(d.get("not_found"))
    if nothing and says_nothing(text):
        return Draft(text, True, reasoning=str(d.get("reasoning", "")), **extra)
    used = cited or {int(x) for x in d.get("used_passages") or [] if str(x).isdigit()}
    return Draft(text, nothing and not cited, nothing and bool(cited), str(d.get("reasoning", "")), used, _clarify(d), sums, **extra)


def says_nothing(text: str) -> bool:
    """Only talks about what the documents do not hold. Citations do not make that an answer."""
    return all(map(is_meta, split_sentences(text)))


def only_missing(drafts: list[dict]) -> bool:
    """Every specialist read its passages and says the answer is not in them."""
    def empty(d: dict) -> bool:
        text = str(d.get("answer", ""))
        return bool(d.get("not_found")) and (not CITATION.search(text) or says_nothing(text))
    return bool(drafts) and all(map(empty, drafts))


async def specialists(t: Turn, team: Team) -> list[dict]:
    async def one(a: str) -> tuple[dict, list]:
        r = await CHAIN.generate(*prompts.specialist(agent_of(a), t.question, team.mine(a), team.first[a], t.profile, t.history,
                                                     t.summary, t.prefs.get("answer_length", "normal"), t.note))
        return {**parse_json(r.text), "agent": a, "agent_name": agent_of(a).name, "provider": r.provider, "model": r.model}, r.events

    out = []
    for r in await asyncio.gather(*(one(a) for a in team.agents), return_exceptions=True):
        if isinstance(r, AllProvidersFailed):
            t.events.extend(r.events)
        elif isinstance(r, Exception):
            t.failed("parse", r)
        else:
            out.append(r[0])
            t.events.extend(r[1])
    return out


async def merge(t: Turn, team: Team, drafts: list[dict]) -> Draft:
    """One answer from what the specialists wrote."""
    who = {"provider": drafts[0]["provider"], "model": drafts[0]["model"], "drafts": drafts}
    useful = [d for d in drafts if not d.get("not_found")]
    if len(useful) < 2:
        return _read((useful or sorted(drafts, key=lambda d: not CITATION.search(str(d.get("answer", "")))))[0], t, **who)
    t.emit("synthesize", "merging the specialists' answers")
    try:
        r = await CHAIN.generate(*prompts.synthesizer(t.question, useful, team.passages, t.profile))
        t.events += r.events
        return _read(parse_json(r.text), t, **who)
    except Exception as e:  # noqa: BLE001
        t.failed("synthesizer", e)
        return _read({"answer": "\n\n".join(f"**{d['agent_name']}:** {d.get('answer', '')}" for d in useful),
                      "reasoning": " ".join(str(d.get("reasoning", "")) for d in useful)}, t, **who)


def extract(t: Turn, team: Team, search_text: str) -> Draft:
    """Offline answer. For a message with several questions, each part is answered from its own passages."""
    if len(t.parts) < 2:
        d = extractive_answer(search_text, team.passages)
        text, used, why, missing = d["answer"], {int(n) for n in d.get("used_passages", [])}, d.get("reasoning", ""), d.get("not_found")
    else:
        texts, used, why = [], set(), ""
        for q in t.parts:
            idx = [i for i, p in enumerate(team.passages) if p.get("part") == q]
            if not idx:
                continue
            d = extractive_answer(q, [team.passages[i] for i in idx])
            back = {n + 1: i + 1 for n, i in enumerate(idx)}          # its own numbering -> the numbering of the whole answer
            texts.append(f"**{q}**\n\n" + CITATION.sub(lambda m, b=back: f"[{b.get(int(m[1]), int(m[1]))}]", d["answer"]))
            used |= {back[int(n)] for n in d.get("used_passages", []) if int(n) in back}
            why = why or d.get("reasoning", "")
        missing = not texts
        if t.missing_parts:
            texts.append("I could not find this part in the documents: " + " ".join(t.missing_parts))
        text = "\n\n".join(texts)
    text = clean_output(text.strip())
    lead = team.agents[0]
    used |= {int(c) for c in CITATION.findall(text)}
    return Draft(text or NOT_FOUND_TEXT, bool(missing) and not CITATION.search(text) or not text, reasoning=why, used=used, extractive=True,
                 drafts=[{"agent": lead, "agent_name": agent_of(lead).name, "not_found": bool(missing)}])


async def check(t: Turn, team: Team, d: Draft, judge: bool) -> tuple[dict, str | None]:
    """The fact check. Returns it with the name of the second model that judged the answer, if one did."""
    ver = await asyncio.to_thread(verify_local, d.text, team.passages, t.standalone,
                                  " ; ".join(str(v) for v in (t.profile or {}).values()), d.sums)
    claims = [r["sentence"] for r in ver["sentences"] if not r.get("meta")]
    if not judge or not t.has_time() or d.extractive or d.not_found or not claims or len(CHAIN.configured()) < 2:
        return ver, None
    try:
        r = await CHAIN.generate(*prompts.judge(t.question, claims, team.passages), avoid=d.provider)       # a different model checks
        t.events += [dict(e, role="judge") for e in r.events]
        return apply_llm_verdicts(ver, parse_json(r.text).get("verdicts", []), f"{r.provider}/{r.model}"), r.provider
    except Exception as e:  # noqa: BLE001
        t.failed("judge", e)
        return ver, None


def problems(ver: dict) -> list[dict]:
    return [r for r in ver["sentences"] if not r.get("meta") and (not r["numbers_ok"] or not r["supported"] or not r["citations"])]


def _faults(ver: dict) -> tuple[int, int]:
    bad = problems(ver)
    return sum(not r["numbers_ok"] for r in bad), len(bad)


async def repair(t: Turn, team: Team, d: Draft, ver: dict) -> tuple[Draft, dict] | None:
    """One more try for an answer that failed the check. None when the first version stays."""
    bad = problems(ver)
    factual = [r for r in ver["sentences"] if not r.get("meta")]
    if not settings.repair or not t.use_ai or d.extractive or d.not_found or not factual:
        return None
    if ver["numbers_ok"] and len(bad) / len(factual) < settings.repair_above:
        return None
    t.emit("repair", f"{len(bad)} sentences to correct")
    try:
        r = await CHAIN.generate(*prompts.repair(t.question, d.text, bad, team.passages))
        t.events += [dict(e, role="repair") for e in r.events]
        new = _read(parse_json(r.text), t, provider=r.provider, model=r.model, drafts=d.drafts)
    except Exception as e:  # noqa: BLE001
        t.failed("repair", e)
        return None
    if new.not_found or not CITATION.search(new.text):
        return None
    new.reasoning, new.clarify, new.partial = new.reasoning or d.reasoning, d.clarify, d.partial or new.partial
    again, _ = await check(t, team, new, judge=False)
    kept = len([r for r in again["sentences"] if not r.get("meta") and r["supported"]])
    before = len([r for r in factual if r["supported"]])
    return (new, again) if _faults(again) < _faults(ver) and kept >= before else None
