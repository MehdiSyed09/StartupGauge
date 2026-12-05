"""Content filter (Module 1, step 10).

check_text(text) lowercases the text, normalises Urdu letters (Arabic and Urdu forms of the same letter,
diacritics, the stretching character), then matches WHOLE words or phrases against the active blocked
terms. Whole-word matching means a normal word that only contains a blocked word is not refused.
The term list is cached for 5 minutes, so a check does not hit the database every time.

Blocked text is never saved or sent to the AI. Only the matched term and the workspace are logged.
"""
from __future__ import annotations

import re
import time
import unicodedata

from fastapi import HTTPException
from sqlalchemy import select

from ..store import db

BLOCKED_MESSAGE = "Your message contains words that are not allowed. Please rephrase."
CACHE_SECONDS = 300

# starting list (about 50): abusive words in English, Urdu script and Roman Urdu, plus off-limits phrases.
# The super admin adds or switches off terms on the console.
SEED_TERMS: list[tuple[str, str]] = [(t, "en") for t in [
    "fuck", "fucking", "fucker", "motherfucker", "shit", "bullshit", "bitch", "bastard", "asshole", "dickhead",
    "cunt", "whore", "slut", "prick", "wanker", "twat", "retard", "porn", "child porn", "kill yourself",
    "go to hell", "son of a bitch", "piss off", "scumbag", "dumbass",
]] + [(t, "ur") for t in [
    "حرامی", "حرامزادہ", "کمینہ", "کمینی", "کنجر", "کنجری", "گانڈو", "چوتیا", "بہن چود", "مادر چود",
    "رنڈی", "گشتی", "کتی", "الو کا پٹھا", "لعنتی", "خبیث", "بے غیرت",
    "harami", "haramzada", "kameena", "kanjar", "gandu", "chutiya", "bhenchod", "madarchod", "randi",
    "gashti", "kutti", "ullu ka pattha", "laanti", "behnchod",
]]

_URDU_MAP = str.maketrans({
    "ي": "ی", "ى": "ی", "ئ": "ی", "ك": "ک", "ة": "ہ", "ۃ": "ہ", "ه": "ہ", "ھ": "ھ", "ۀ": "ہ",
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ؤ": "و", "ے": "ے", "ۓ": "ے",
})
_DIACRITICS = re.compile(r"[ً-ٰٟۖ-ۭـ‌‍]")
_cache: dict = {"at": 0.0, "terms": []}


def normalise(text: str) -> str:
    t = unicodedata.normalize("NFKC", text or "").lower()
    t = _DIACRITICS.sub("", t).translate(_URDU_MAP)
    t = re.sub(r"[^\w\s]", " ", t)          # punctuation splits words ("sh!t" stays one word: \w excludes "!")
    return " ".join(t.split())


def _terms() -> list[tuple[str, str]]:
    if time.time() - _cache["at"] > CACHE_SECONDS or not _cache["terms"]:
        with db.engine().connect() as c:
            rows = c.execute(select(db.blocked_term.c.term).where(db.blocked_term.c.is_active.is_not(False))).all()
        _cache["terms"] = [(r.term, normalise(r.term)) for r in rows]
        _cache["at"] = time.time()
    return _cache["terms"]


def clear_cache() -> None:
    _cache["at"] = 0.0


def check_text(text: str) -> dict:
    """Returns {"allowed": True} or {"allowed": False, "term": <the blocked term>}."""
    norm = f" {normalise(text)} "
    if norm.strip():
        for original, t in _terms():
            if t and f" {t} " in norm:
                return {"allowed": False, "term": original}
    return {"allowed": True, "term": None}


def require_clean(text: str | None, where: str, user_id: str | None = None, workspace_id: str | None = None) -> None:
    """Refuse blocked text with the standard message and log the attempt (term and workspace only)."""
    if not text:
        return
    res = check_text(text)
    if not res["allowed"]:
        db.audit("blocked_text", f"{where}: '{res['term']}'", user_id, target_type=where,
                 workspace_id=workspace_id, details={"term": res["term"], "where": where})
        raise HTTPException(400, BLOCKED_MESSAGE)
