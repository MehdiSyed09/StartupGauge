"""Turns a founder's onboarding answers into a profile StartupGauge can act on.

  1. validate   answers are checked against the allowed options (nothing free-form reaches the rules)
  2. derive     the answers are compared with the database:
                  * the rules table          -> which laws, registrations and standards apply
                  * the knowledge base       -> which documents best match the founder's own description
                  * the agent list           -> which specialists matter most for this startup
  3. checklist  every matched rule is checked against the documents and shown with its source
  4. suggest    recommended questions, written for this startup
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter

from fastapi import HTTPException

from ..agents.registry import AGENTS
from . import questions as Q
from .rules import RULES_BY_ID, match

AGENT_HINTS = {
    "software": ["digital", "tax", "legal"], "ecommerce": ["legal", "tax", "digital"],
    "fintech": ["digital", "funding", "legal"], "health": ["standards", "digital", "legal"],
    "hardware": ["standards", "tax", "digital"], "food": ["standards", "legal", "tax"],
    "education": ["legal", "tax", "marketing"], "manufacturing": ["standards", "tax", "legal"],
    "agriculture": ["legal", "tax", "funding"], "logistics": ["legal", "tax", "digital"],
    "media": ["legal", "marketing", "tax"], "services": ["legal", "tax", "marketing"], "other": ["legal", "tax"],
    "saas": ["digital", "tax", "legal"],
}
GOAL_AGENT = {"register": "legal", "tax": "tax", "compliance": "standards", "investors": "funding",
              "pitch": "marketing", "market": "marketing"}


def _one(answers: dict, key: str, options: dict, required: bool) -> str | None:
    v = answers.get(key)
    if v in (None, ""):
        if required:
            raise HTTPException(400, f"Please answer the question about your {key.replace('_', ' ')}.")
        return None
    if v not in options:
        raise HTTPException(400, f"'{v}' is not a valid choice for {key}.")
    return v


def _many(answers: dict, key: str, options: dict, required: bool, max_n: int = 20) -> list[str]:
    v = answers.get(key) or []
    if not isinstance(v, list) or any(x not in options for x in v):
        raise HTTPException(400, f"Some choices for {key} are not valid.")
    if required and not v:
        raise HTTPException(400, f"Please pick at least one option for {key}.")
    return list(dict.fromkeys(v))[:max_n]


def validate(answers: dict) -> dict:
    from ..security import clean_text
    p = {
        "startup_name": clean_text(answers.get("startup_name"), "the startup name", 80),
        "sector": _one(answers, "sector", Q.SECTORS, True),
        "description": clean_text(answers.get("description"), "the description", 400, required=True),
        "stage": _one(answers, "stage", Q.STAGES, True),
        "funding_now": _one(answers, "funding_now", Q.FUNDING_NOW, False),
        "raise_plan": _one(answers, "raise_plan", Q.RAISE_PLAN, False),
        "legal_form": _one(answers, "legal_form", Q.LEGAL_FORMS, True),
        "province": _one(answers, "province", Q.PROVINCES, True),
        "city": clean_text(answers.get("city"), "the city", 60),
        "team_size": _one(answers, "team_size", Q.TEAM_SIZES, True),
        "customers": _many(answers, "customers", Q.CUSTOMERS, True),
        "activities": _many(answers, "activities", Q.ACTIVITIES, False),
        "goals": _many(answers, "goals", Q.GOALS, True, 3),
    }
    if len(p["description"].split()) < 4:
        raise HTTPException(400, "Please describe your startup in a full sentence, so we can match it to the right laws.")
    return p


def profile_hash(p: dict) -> str:
    return hashlib.sha1(json.dumps(p, sort_keys=True).encode()).hexdigest()[:12]


def summary_line(p: dict) -> str:
    """One plain sentence describing the startup, used in prompts and on screen."""
    name = p.get("startup_name") or "The startup"
    where = Q.label("province", p.get("province") or "")
    city = f"{p['city']}, " if p.get("city") else ""
    return (f"{name}: {Q.label('sector', p.get('sector') or '')} startup in {city}{where}, "
            f"{Q.label('stage', p.get('stage') or '').lower()}, set up as {Q.label('legal_form', p.get('legal_form') or '').lower()}, "
            f"team of {Q.label('team_size', p.get('team_size') or '').lower()}. What it does: {p.get('description', '')}")


def for_prompt(p: dict, derived: dict | None = None) -> dict:
    """The profile as the agents see it: readable labels instead of option keys."""
    out = {
        "startup": summary_line(p),
        "customers": ", ".join(Q.label("customers", c) for c in p.get("customers") or []),
        "activities": "; ".join(Q.label("activities", a) for a in p.get("activities") or []) or "none ticked",
        "funding": ", ".join(x for x in [Q.label("funding_now", p.get("funding_now") or ""),
                                         Q.label("raise_plan", p.get("raise_plan") or "")] if x),
        "wants help with": ", ".join(Q.label("goals", g) for g in p.get("goals") or []),
    }
    facts = []                                   # Module 1: answers from the 4-step form, when given
    for k, name in (("secp_incorporated", "SECP incorporated"), ("has_ntn", "has an NTN"), ("pseb_registered", "PSEB registered"),
                    ("sells_abroad", "sells services abroad"), ("online_payments", "takes online payments"),
                    ("has_privacy_policy", "has a privacy policy"), ("has_terms", "has terms of service")):
        if p.get(k) in ("yes", "no"):
            facts.append(f"{name}: {p[k]}")
    if p.get("customer_locations"):
        facts.append("customers in " + ", ".join(Q.label("customer_locations", x) for x in p["customer_locations"]))
    if p.get("data_collected"):
        facts.append("data collected: " + ", ".join(Q.label("data_collected", x) for x in p["data_collected"]).lower())
    if p.get("data_storage"):
        facts.append("data stored: " + Q.label("data_storage", p["data_storage"]).lower())
    if facts:
        out["registration and data"] = "; ".join(facts)
    if derived and derived.get("rules"):
        out["checks that apply"] = "; ".join(RULES_BY_ID[r].title for r in derived["rules"][:12] if r in RULES_BY_ID)
    return out


def search_terms(p: dict) -> str:
    """Words added to the search for personal questions ("what do I need..."), so the search
    finds rules for THIS business rather than general ones."""
    # kept short on purpose: a long profile would drown the question itself in the search
    province = {"punjab": "Punjab", "sindh": "Sindh", "ict": "Islamabad", "kp": "Khyber Pakhtunkhwa",
                "balochistan": "Balochistan"}.get(p.get("province") or "", "")
    form = {"llp": "limited liability partnership", "smc": "single member company",
            "private_limited": "private limited company", "partnership": "partnership firm",
            "sole_proprietor": "sole proprietor"}.get(p.get("legal_form") or "", "")
    return " ".join(x for x in (province, form) if x)


def for_rules(p: dict) -> dict:
    """Module 1: the 4-step form's extra answers also feed the rules table, by adding the matching
    activity or customer group (nothing the founder ticked is removed)."""
    q = dict(p)
    acts_, custs_ = set(q.get("activities") or []), set(q.get("customers") or [])
    if q.get("sector") == "saas":
        q["sector"] = "software"
    data = set(q.get("data_collected") or [])
    if data & {"contact", "cnic", "payment", "health", "children", "location"}:
        acts_.add("personal_data")
    if "health" in data:
        acts_.add("health_data")
    if "payment" in data or q.get("online_payments") == "yes":
        acts_.add("online_payments")
    if q.get("sells_abroad") == "yes":
        acts_.add("exports_services")
    if set(q.get("customer_locations") or []) - {"pakistan", "not_sure"}:
        custs_.add("abroad")
    if q.get("raising_money") == "yes" and q.get("raise_plan") not in ("6m", "12m"):
        q["raise_plan"] = "12m"
    q["activities"], q["customers"] = sorted(acts_), sorted(custs_ - {"not_sure"})
    return q


def derive(p: dict) -> dict:
    """Compare the answers with the database and work out the founder's profile."""
    from ..retrieval import models
    from ..retrieval.index import INDEX
    rules = match(for_rules(p))

    weights = Counter()
    for i, a in enumerate(AGENT_HINTS.get(p.get("sector") or "other", [])):
        weights[a] += 3 - i
    for g in p.get("goals") or []:
        if g in GOAL_AGENT:
            weights[GOAL_AGENT[g]] += 2
    for r in rules:
        weights[r.agent] += 1
    agents = [a for a, _ in weights.most_common() if a in AGENTS][:3]

    # documents closest in meaning to the founder's own description (the knowledge base is searched)
    docs = []
    if INDEX.rows:
        qv = models.embed_query(search_terms(p))
        hits = INDEX.dense_search(qv, 60)
        votes = Counter()
        for rank, (idx, _) in enumerate(hits):
            votes[INDEX.rows[idx]["doc_id"]] += 1 / (rank + 3)
        titles = {d["doc_id"]: d["title"] for d in INDEX.documents}
        docs = [{"doc_id": d, "title": titles.get(d, d)} for d, _ in votes.most_common(6)]

    segment = f"{Q.label('sector', p['sector'])}, {Q.label('stage', p['stage']).lower()}"
    return {"segment": segment, "summary": summary_line(p), "agents": agents,
            "agent_names": [AGENTS[a].name for a in agents], "rules": [r.id for r in rules],
            "documents": docs, "profile_hash": profile_hash(p)}


def recommended_questions(p: dict, derived: dict) -> list[dict]:
    """Questions worth asking next, written for this startup."""
    sector = {"software": "software", "ecommerce": "e-commerce", "fintech": "fintech", "health": "health",
              "hardware": "hardware or wearables", "food": "food", "education": "edtech", "manufacturing": "manufacturing",
              "agriculture": "agritech", "logistics": "logistics", "media": "media", "services": "services"}.get(p.get("sector") or "", "")
    stage = {"idea": "at the idea stage", "building": "that is still building its product", "launched": "with its first customers",
             "growing": "that is growing revenue", "scaling": "that is scaling up"}.get(p.get("stage") or "", "")
    startup = (("an " if sector[:1] in "aeiou" else "a ") + f"{sector} startup") if sector else "a startup"
    out = []
    goal_qs = {
        "investors": [f"How can {startup} {stage} find investors in Pakistan?".replace("  ", " "),
                      "What questions will investors ask me, and how should I answer them?"],
        "pitch": [f"What slides should a seed pitch deck for {startup} have?",
                  "How do I explain my traction and market size in a pitch deck?"],
        "market": [f"What do reports say about the {sector or 'startup'} market in Pakistan?"],
        "tax": ["Which taxes does my startup have to register for?"],
        "register": ["Which legal structure is best for my startup, and how do I register it?"],
        "compliance": ["Which licences and standards apply to my product?"],
    }
    for g in p.get("goals") or []:
        for q in goal_qs.get(g, []):
            out.append({"question": q, "why": f"You asked for help with {Q.label('goals', g).lower()}."})
    for rid in derived.get("rules", []):
        r = RULES_BY_ID.get(rid)
        if r and r.questions:
            out.append({"question": r.questions[0], "why": r.title})
    seen, uniq = set(), []
    for x in out:
        if x["question"] not in seen:
            seen.add(x["question"])
            uniq.append(x)
    return uniq[:12]


def build_checklist(p: dict, derived: dict) -> list[dict]:
    """For every rule that applies, find the passage in the documents that backs it up."""
    from ..agents.extractive import best_sentence
    from ..agents.orchestrator import clean_output
    from ..config import settings
    from ..retrieval.hybrid import retrieve
    items = []
    # provincial laws: search for the founder's own province first, and prefer its law
    where = {"punjab": "Punjab", "sindh": "Sindh", "ict": "Islamabad", "kp": "Khyber Pakhtunkhwa",
             "balochistan": "Balochistan"}.get(p.get("province") or "", "")
    provincial = {"consumer_protection", "sales_tax_services"}       # laws that differ by province
    for rid in derived.get("rules", []):
        r = RULES_BY_ID[rid]
        query = f"{where} {r.query}" if where and rid in provincial else r.query
        # the rule's own agent first; if its index has nothing strong, every document is searched
        passages, _ = retrieve(query, [r.agent], k_final=4, rerank_depth=20)
        if not passages or passages[0]["rerank"] < settings.abstain_rerank_logit:
            wider, _ = retrieve(query, None, k_final=4, rerank_depth=20)
            passages = sorted(passages + wider, key=lambda x: -x["rerank"])
        local = [x for x in passages if where and where.lower() in x["title"].lower()]
        top = (local or passages or [None])[0]
        found = bool(top) and top["rerank"] >= settings.abstain_rerank_logit
        note = None
        if found and rid in provincial and where and not local:
            note = (f"The {where} law on this is not in the knowledge base yet, so this passage comes from a "
                    f"federal or another province's law. Check with your provincial authority.")
        items.append({
            "id": r.id, "title": r.title, "why": r.why, "kind": r.kind, "agent": r.agent,
            "agent_name": AGENTS[r.agent].name, "question": r.questions[0] if r.questions else None,
            "found": found, "note": note,
            "source": ({"doc_id": top["doc_id"], "title": top["title"], "section": top["section"],
                        "page_start": top["page_start"], "page_end": top["page_end"],
                        "quote": clean_output(best_sentence(query, top["text"])), "score": top["rerank"]} if found else None),
        })
    return items
