"""Check and balance: does every sentence of the answer really come from the sources?

Local verifier (always runs, offline, ~100 ms):
  * citation check   - every [n] must point to a passage that exists
  * support check    - cross-encoder scores each sentence against the passages it cites
  * number check     - every number in a sentence (30, thirty, 16 months, Rs. 5,000, 18%) must
                       appear in the cited passages; catches the most dangerous kind of error
LLM judge (optional): a *different* model from the one that wrote the answer re-checks each
claim (Gemini writes -> Groq checks, or the other way round).
"""
from __future__ import annotations

import re

from ..config import settings
from ..retrieval import models

_UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                       "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()) if w != "_"}
_SCALE = {"hundred": 100, "thousand": 1000, "lakh": 100000, "million": 1000000, "crore": 10000000}
_NUMWORD = re.compile(r"\b((?:%s)(?:[\s-]+(?:and[\s-]+)?(?:%s))*)\b" % (
    "|".join(list(_UNITS) + list(_TENS) + list(_SCALE)), "|".join(list(_UNITS) + list(_TENS) + list(_SCALE))), re.I)
_DIGITS = re.compile(r"\d[\d,]*(?:\.\d+)?")
_CIT = re.compile(r"\[(\d+)\]")


def _words_to_int(phrase: str) -> int | None:
    total, cur, seen = 0, 0, False
    for w in re.split(r"[\s-]+", phrase.lower()):
        if w == "and" or not w:
            continue
        if w in _UNITS:
            cur += _UNITS[w]
        elif w in _TENS:
            cur += _TENS[w]
        elif w in _SCALE:
            cur = max(cur, 1) * _SCALE[w]
            if _SCALE[w] >= 1000:
                total, cur = total + cur, 0
        else:
            return None
        seen = True
    return total + cur if seen else None


def numbers_in(text: str) -> set[str]:
    out = set()
    for m in _DIGITS.findall(text):
        v = m.replace(",", "").rstrip(".")
        if v and len(v) <= 12:
            out.add(v.lstrip("0") or "0")
    for m in _NUMWORD.findall(text):
        n = _words_to_int(m)
        if n is not None:
            out.add(str(n))
    return out


def split_sentences(answer: str) -> list[str]:
    text = re.sub(r"(?m)^\s*(?:[-*•]|\d+\.)\s+", "", answer)          # bullets / numbered lists
    text = re.sub(r"[*_#`]+", "", text)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z\"(])|\n+", text)
    return [p.strip() for p in parts if len(re.sub(_CIT, "", p).split()) >= 4]


def _is_meta(sentence: str) -> bool:
    """Sentences that talk about the documents rather than state a fact need no support."""
    s = sentence.lower()
    return any(k in s for k in ("here is what the documents say", "could not find", "not covered", "do not mention", "does not mention",
                                "not in the documents", "passages do not", "documents do not", "not specified"))


def verify_local(answer: str, passages: list[dict]) -> dict:
    sentences = split_sentences(answer)
    results, n_cited = [], 0
    for s in sentences:
        cites = [int(c) for c in _CIT.findall(s)]
        valid = [c for c in cites if 1 <= c <= len(passages)]
        clean = _CIT.sub("", s).strip()
        if _is_meta(clean):
            results.append({"sentence": clean, "citations": valid, "supported": True, "score": None,
                            "numbers_ok": True, "meta": True})
            continue
        if valid:
            n_cited += 1
        pool_ids = valid or list(range(1, len(passages) + 1))
        pool = [passages[i - 1] for i in pool_ids]
        scores = models.rerank_scores(clean, [p["text"] for p in pool]) if pool else []
        best = max(scores) if scores else -99.0
        best_p = pool_ids[scores.index(best)] if scores else None
        nums = numbers_in(clean) - {str(c) for c in cites}
        src_nums = set().union(*(numbers_in(p["text"]) for p in pool)) if pool else set()
        missing = sorted(n for n in nums if n not in src_nums)
        results.append({"sentence": clean, "citations": valid, "invalid_citations": [c for c in cites if c not in valid],
                        "supported": best > settings.support_threshold and not missing,
                        "score": round(best, 2), "best_passage": best_p,
                        "numbers_ok": not missing, "unverified_numbers": missing})
    factual = [r for r in results if not r.get("meta")]
    supported = sum(1 for r in factual if r["supported"])
    return {
        "method": "local cross-encoder + number check",
        "sentences": results,
        "support_ratio": round(supported / len(factual), 3) if factual else 1.0,
        "citation_coverage": round(n_cited / len(factual), 3) if factual else 1.0,
        "numbers_ok": all(r["numbers_ok"] for r in factual),
    }


def apply_llm_verdicts(local: dict, verdicts: list[dict], judge_name: str) -> dict:
    factual = [r for r in local["sentences"] if not r.get("meta")]
    by_claim = {v.get("claim"): v for v in verdicts if isinstance(v, dict)}
    for i, r in enumerate(factual, start=1):
        v = by_claim.get(i)
        if v is None:
            continue
        r["llm_supported"] = bool(v.get("supported"))
        r["llm_note"] = str(v.get("note", ""))[:200]
        # both checks must agree for "supported": the model's judgement AND the number check
        r["supported"] = r["llm_supported"] and r["numbers_ok"]
    sup = sum(1 for r in factual if r["supported"])
    local["support_ratio"] = round(sup / len(factual), 3) if factual else 1.0
    local["method"] = f"cross-model judge ({judge_name}) + local number check"
    return local
