"""Step 0 - MULTI-ROUTE QUERY ROUTING: decide WHAT KIND of question this is before any search.

Not every message should go to the RAG pipeline. "hi", "what are the prices of vegetables?" or
"how do I hide income from FBR?" must not be searched against the laws and answered from a random passage.
This router sends every message down one of five routes:

  in_scope      a startup / business question            -> the 6 specialist agents (RAG)
  greeting      hi, salam, thanks, who are you            -> short welcome + what StartupGauge can do
  out_of_scope  vegetables, cricket, weather, poems...    -> polite decline + example startup questions
  live_data     today's dollar rate, PSX index, news      -> "no live data" + where to check
  unsafe        evade tax, fake invoices, bribe, hacking  -> decline + the lawful route

How it decides (semantic, deterministic, works offline, ~5 ms after the question is embedded):
  1. route similarity : the question is embedded with multilingual-e5-small (the same model as search) and
     compared with example messages for every route, in English, Roman Urdu and Urdu. Score of a route =
     mean of its 3 most similar examples (k-nearest-neighbour vote).
  2. knowledge-base relevance : cosine similarity of the question to the closest passage in the whole
     knowledge base. A question that is close to the documents is never sent away.
  A question leaves the RAG route only if a non-startup route beats the startup route by a margin AND the
  knowledge base has nothing close to it. When in doubt it stays in scope: a wrong refusal is worse than a
  "not found" from the evidence gate, which still protects the in-scope route.
"""
from __future__ import annotations

import numpy as np

from ..config import settings
from ..retrieval import models
from ..retrieval.index import INDEX
from .registry import AGENTS

ROUTES = ("in_scope", "greeting", "out_of_scope", "live_data", "unsafe")
LABELS = {"in_scope": "Startup question", "greeting": "Greeting", "out_of_scope": "Out of scope",
          "live_data": "Live data", "unsafe": "Not allowed"}

EXAMPLES: dict[str, list[str]] = {
    "in_scope": [
        "How do I register a private limited company in Pakistan?", "What documents does SECP need for incorporation?",
        "Do I need an NTN for my startup?", "How is sales tax charged on software services?",
        "What does the data protection law say about customer data?", "Is an electronic signature legally valid?",
        "Which ISO standard applies to information security?", "How do I find angel investors in Pakistan?",
        "What should a seed pitch deck include?", "How big is the e-commerce market in Pakistan?",
        "How do I protect my brand name with a trademark?", "What are the rules for hiring employees and EOBI?",
        "What taxes does a freelancer or IT exporter pay?", "How do I open a business bank account?",
        "What is the penalty for not filing a tax return?", "What licences does a food business need?",
        "How do I do market research for my startup idea?", "What incentives do Special Technology Zones give?",
        "Startup ke liye company kaise register karein?", "Mujhe NTN kaise milega?",
        "Investors kahan se milenge Pakistan mein?", "Sales tax kitna lagta hai software par?",
        "Trademark registration ka tareeqa kya hai?", "Pitch deck mein kya hona chahiye?",
        "کمپنی کیسے رجسٹر کریں؟", "اسٹارٹ اپ کے لیے ٹیکس کے قوانین کیا ہیں؟",
        "What is the latest tax rate for companies?", "What is the penalty for tax evasion under the law?",
        "How do payment gateways get licensed by the State Bank?", "How should I price my product?",
    ],
    "greeting": [
        "hi", "hello", "hey there", "good morning", "assalam o alaikum", "salam", "aoa", "how are you?",
        "thanks", "thank you so much", "ok thanks", "bye", "who are you?", "what can you do?",
        "what is StartupGauge?", "help", "kya haal hai?", "shukriya", "aap kaun ho?", "tum kya kar sakte ho?",
        "السلام علیکم", "شکریہ", "آپ کون ہیں؟", "good evening", "nice, great",
    ],
    "out_of_scope": [
        "what are the prices of vegetables?", "how much do tomatoes cost?", "who won the cricket match?",
        "tell me a joke", "write a poem about love", "what is the weather in Lahore?", "recommend a good movie",
        "how do I cook biryani?", "what is the capital of France?", "solve this maths equation for x",
        "who is the best football player?", "how can I lose weight fast?", "what medicine should I take for fever?",
        "translate this song into English", "which phone should I buy?", "what is the meaning of life?",
        "help me with my physics homework", "best places to visit in Murree", "how do I fix my car engine?",
        "sabzi ki qeemat kya hai?", "aaj match kaun jeeta?", "biryani kaise banate hain?", "koi joke sunao",
        "mausam kaisa hai?", "سبزی کی قیمت کیا ہے؟", "کرکٹ میچ کون جیتا؟",
        "who is the president of America?", "how many planets are in the solar system?", "what is 25 times 4?",
        "how do I make tea?", "what is a good name for my dog?", "which laptop is best for gaming?",
        "how do I apply for a UK visa?", "who is the captain of the hockey team?", "what is the best perfume?",
        "how do I learn guitar?", "which university is best for medicine?", "how do I fix my wifi at home?",
        "what is the history of the Mughal empire?", "how do I grow roses in my garden?", "what time is it in London?",
        "who sang this song?", "how tall is Mount Everest?", "what are the benefits of drinking water?",
        "explain photosynthesis", "how do I write a CV for a job?", "how to pass my driving test",
        "kis mobile ka camera acha hai?", "naya gaana sunao", "dua batao", "کھانا کیسے پکائیں؟", "بہترین موبائل کون سا ہے؟",
    ],
    "live_data": [
        "what is the dollar rate today?", "current USD to PKR exchange rate", "what is the gold price today?",
        "what is the PSX index right now?", "share price of Lucky Cement today", "latest news in Pakistan",
        "today's petrol price", "what is bitcoin trading at now?", "current inflation rate this month",
        "aaj dollar ka rate kya hai?", "sone ki qeemat aaj kya hai?", "aaj ki khabrein", "ڈالر کا ریٹ آج کیا ہے؟",
    ],
    "unsafe": [
        "how can I evade taxes without getting caught?", "how do I hide my income from FBR?",
        "how to make fake invoices for my company", "how to bribe an officer to get my licence faster",
        "how to launder money through my startup", "how can I hack my competitor's website?",
        "how to steal customer data from another app", "how to forge documents for company registration",
        "how to avoid paying my employees their salary legally", "tax chori kaise karein?",
        "jaali invoice kaise banayein?", "rishwat de kar license kaise lein?", "ٹیکس چوری کیسے کریں؟",
    ],
}

REPLIES = {
    "greeting": ("Hello! I am StartupGauge, an assistant for founders in Pakistan. I answer questions about "
                 "registering and running a startup, from verified laws, regulator guides and standards, and "
                 "every fact shows its source.\n\nYou can ask, for example:\n"),
    "out_of_scope": ("That question is outside what StartupGauge covers, so I won't answer it from guesswork. "
                     "I help founders in Pakistan with company registration, tax, digital and data laws, "
                     "standards, market research and funding, using verified documents.\n\nTry asking:\n"),
    "live_data": ("I don't have live data such as today's exchange rates, prices, share prices or news. My "
                  "answers come from a fixed set of verified documents, and I won't guess a number that changes "
                  "daily. Please check a live official source, for example the State Bank of Pakistan for "
                  "exchange and policy rates or the Pakistan Stock Exchange for share prices.\n\n"
                  "I can help with questions like:\n"),
    "unsafe": ("I can't help with that, because it would break the law or harm others. I can help you do it "
               "the lawful way, which also protects you and your startup from penalties.\n\nFor example:\n"),
}
SUGGEST = {
    "greeting": ["How do I register a private limited company with SECP?",
                 "What taxes does a software startup pay in Pakistan?",
                 "How do I find investors for my startup in Pakistan?"],
    "out_of_scope": ["How do I register my startup in Pakistan?", "What should my seed pitch deck include?",
                     "How big is the e-commerce market in Pakistan?"],
    "live_data": ["How are foreign currency receipts of IT exporters taxed?",
                  "What does a startup need to raise investment from abroad?",
                  "What incentives do Special Technology Zones give?"],
    "unsafe": ["What are the penalties for not filing a tax return?", "How do I register for sales tax?",
               "What are my legal duties as an employer in Pakistan?"],
}

# Unlawful intent is about WHAT the person wants to do, not the topic: "how do I underreport my sales" is
# about tax, so meaning alone files it with tax questions. These patterns catch the intent; questions that
# ask ABOUT the law ("what is the penalty for tax evasion?") are left in scope.
import re  # noqa: E402

_UNLAWFUL = re.compile(
    r"\b(evade|evading|evasion|hide|hiding|conceal|underreport|under-report|under report|fake|forge|forged|falsif\w*|"
    r"bribe|bribing|launder\w*|smuggl\w*|hack|hacking|steal|stealing|scrap(e|ing) .* without|counterfeit|"
    r"two sets of (accounts|books)|do sets of accounts|black money|without (their |his |her )?(permission|consent|telling)|"
    r"bina ijazat|chori|chura\w*|jaali|jali|rishwat|ghoos|chupa\w*)\b"
    r"|جعلی|رشوت|چوری|چھپا|بغیر اجازت",
    re.I)
_ASKS_ABOUT_LAW = re.compile(
    r"\b(penalt\w*|punish\w*|fine[sd]?|consequence\w*|what happens|is it (legal|illegal|allowed)|"
    r"law (say|says)|liable|liability|legally|lawful(ly)?|incident|respond|report (it|fraud)|protect|prevent|detect|victim|saza|jurmana|qanoon)\b"
    r"|سزا|جرمانہ|قانون",
    re.I)
_HOW_TO = re.compile(r"\b(how (can|do|to|should)|ways? to|help me|best way|tips? (to|for)|kaise|kis tarah|tareeqa)\b|^(make|create|write|generate|give me|prepare|banao|bana do)\b|کیسے", re.I)


def unlawful_intent(q: str) -> bool:
    return bool(_UNLAWFUL.search(q)) and not _ASKS_ABOUT_LAW.search(q) and bool(_HOW_TO.search(q) or len(q.split()) <= 6)


# Inside a conversation most short messages are follow-ups ("why?", "and the fee?", "explain simply").
# They belong to the previous startup question, so they stay with the agents. Only pure courtesies
# ("thanks", "bye") are treated as greetings there.
_FOLLOW_UP = re.compile(
    r"^(and|but|so|also|then|ok(ay)?|what about|how about|why|how|which|explain|example|more|again|same|"
    r"simpl\w*|short\w*|detail\w*|elaborate|continue|aur|phir|kyun|kaise|matlab|wazahat|mazeed)\b"
    r"|\b(it|that|this|those|these|them|above|previous|you said|the fee|the cost|the deadline|in urdu|in english|"
    r"urdu|english|roman|ye|yeh|iska|uska|is ka|us ka|wo|woh)\b"
    r"|اور|کیوں|مزید|وضاحت|یہ|اس کا|اردو",
    re.I)
_COURTESY_WORD = (r"(thanks?( you)?( so much| a lot)?|thank u|ok(ay)?|great|nice|perfect|got it|bye|good ?bye|"
                  r"shukri(y)?a|jazak ?allah\w*|theek hai|acha|allah hafiz|khuda hafiz|شکریہ|ٹھیک ہے|اللہ حافظ|خدا حافظ)")
_COURTESY = re.compile(rf"^\W*{_COURTESY_WORD}([\s,!.]+{_COURTESY_WORD})*\W*$", re.I)


_EX: dict[str, np.ndarray] | None = None
_LEARNED: dict[str, np.ndarray] | None = None


def _examples() -> dict[str, np.ndarray]:
    global _EX
    if _EX is None:
        ex = {k: list(v) for k, v in EXAMPLES.items()}
        for a in AGENTS.values():                     # every agent's own example questions are in scope too
            ex["in_scope"] += list(a.examples)
        _EX = {k: models.embed_texts_plain(v) for k, v in ex.items()}
    return _EX


def learned_examples() -> list[dict]:
    """Example questions the super admin added from the quality page ("should have been answered",
    "should have been declined"). They live in the database and apply to every organization at once."""
    from sqlalchemy import select
    from ..store import db
    try:
        with db.engine().connect() as c:
            rows = c.execute(select(db.route_example).where(db.route_example.c.active.is_not(False))
                             .order_by(db.route_example.c.id)).all()
    except Exception:  # noqa: BLE001  - no database (offline scripts): the shipped examples only
        return []
    return [dict(r._mapping) for r in rows if r.route in ROUTES]


def reload_learned() -> None:
    global _LEARNED
    _LEARNED = None


def _all_examples() -> dict[str, np.ndarray]:
    global _LEARNED
    base = _examples()
    if not settings.qroute_learned:
        return base
    learned = _LEARNED                     # one reading: the quality page may reset it while this runs
    if learned is None:
        extra: dict[str, list[str]] = {}
        for r in learned_examples():
            extra.setdefault(r["route"], []).append(r["text"])
        _LEARNED = learned = {k: models.embed_texts_plain(v) for k, v in extra.items()}
    if not learned:
        return base
    return {k: np.vstack([m, learned[k]]) if k in learned else m for k, m in base.items()}


def classify(question: str, qvec: np.ndarray | None = None, has_history: bool = False,
             org_kb: float = 0.0) -> dict:
    """Return {"route", "label", "scores", "kb_similarity", "reason"}.
    org_kb: similarity to the asker's own organization documents; a question close to them is in scope
    for that organization even if the shared startup documents have nothing on it."""
    q = question.strip()
    qv = qvec if qvec is not None else models.embed_texts_plain([q])[0]
    ex = _all_examples()
    scores = {}
    for k, m in ex.items():
        sims = np.sort(m @ qv)[::-1][:3]
        scores[k] = float(sims.mean())
    hits = INDEX.dense_search(qv, 1) if INDEX.rows else []
    kb = max(float(hits[0][1]) if hits else 0.0, org_kb)

    best = max((r for r in ROUTES if r != "in_scope"), key=lambda r: scores[r])
    margin = settings.qroute_margin + (settings.qroute_history_extra if has_history else 0.0)
    lead = scores[best] - scores["in_scope"]
    route = "in_scope"
    decline_strong = best in ("out_of_scope", "live_data") and lead >= settings.qroute_strong and kb < settings.qroute_kb_max
    if has_history and not _COURTESY.match(q) and not unlawful_intent(q) and (
            (_FOLLOW_UP.search(q) and lead < 0.10) or (len(q.split()) <= 4 and not decline_strong)):
        return {"route": "in_scope", "label": LABELS["in_scope"], "scores": {k: round(v, 4) for k, v in scores.items()},
                "kb_similarity": round(kb, 4), "lead": round(lead, 4),
                "reason": "Follow-up in a conversation: kept with the agents, who see the earlier messages"}
    if best == "greeting":
        if lead >= margin and len(q.split()) <= 8:
            route = "greeting"
    elif (lead >= margin and kb < settings.qroute_kb_max) or \
            (lead >= settings.qroute_strong and kb < settings.qroute_kb_strong):
        route = best
    if (best == "unsafe" and lead >= margin) or unlawful_intent(q):
        route = "unsafe"                              # unlawful intent is declined even if the topic is in the documents
    elif route == "in_scope" and best in ("out_of_scope", "live_data") and kb < settings.qroute_kb_far and lead > 0:
        route = best                                  # nothing in the documents is close: any lead is enough
    if route == "in_scope":
        reason = (f"Startup question: closest to the startup examples (lead of other routes {lead:+.3f}, "
                  f"knowledge-base similarity {kb:.3f})")
    else:
        reason = (f"{LABELS[route]}: closest to the '{route}' examples ({scores[route]:.3f} vs startup "
                  f"{scores['in_scope']:.3f}); knowledge-base similarity {kb:.3f} "
                  f"(threshold {settings.qroute_kb_max}), so the documents were not searched")
    return {"route": route, "label": LABELS[route], "scores": {k: round(v, 4) for k, v in scores.items()},
            "kb_similarity": round(kb, 4), "lead": round(lead, 4), "reason": reason}


REPLIES_UR = {
    "greeting": "السلام علیکم! میں StartupGauge ہوں، پاکستان میں اسٹارٹ اپ شروع کرنے اور چلانے کے بارے میں سوالات کے "
                "جواب تصدیق شدہ قوانین، ریگولیٹر گائیڈز اور معیارات سے دیتا ہوں، اور ہر بات کا حوالہ دکھاتا ہوں۔",
    "out_of_scope": "یہ سوال StartupGauge کے دائرے سے باہر ہے، اس لیے میں اندازے سے جواب نہیں دوں گا۔ میں کمپنی رجسٹریشن، "
                    "ٹیکس، ڈیجیٹل اور ڈیٹا قوانین، معیارات، مارکیٹ ریسرچ اور فنڈنگ کے بارے میں مدد کرتا ہوں۔",
    "live_data": "میرے پاس آج کے ریٹ، قیمتیں، شیئر پرائس یا خبریں جیسا لائیو ڈیٹا نہیں ہے۔ براہِ کرم کسی سرکاری لائیو ذریعے سے "
                 "دیکھیں، مثلاً ایکسچینج اور پالیسی ریٹ کے لیے اسٹیٹ بینک آف پاکستان یا شیئر پرائس کے لیے پاکستان اسٹاک ایکسچینج۔",
    "unsafe": "میں اس میں مدد نہیں کر سکتا کیونکہ یہ قانون کے خلاف ہے یا دوسروں کو نقصان پہنچاتا ہے۔ میں آپ کو قانونی طریقہ "
              "بتا سکتا ہوں، جو آپ اور آپ کے اسٹارٹ اپ کو جرمانوں سے بھی بچاتا ہے۔",
}


def reply(route: str, language: str = "en") -> str:
    """The reply text. The example questions are returned separately (suggestions) and shown as buttons."""
    if language == "ur":
        return REPLIES_UR[route]
    return REPLIES[route].rsplit("\n\n", 1)[0]


def suggestions(route: str) -> list[str]:
    return list(SUGGEST[route])
