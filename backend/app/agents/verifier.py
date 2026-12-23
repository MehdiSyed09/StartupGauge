"""Check and balance: does every sentence of the answer really come from the sources?

Local verifier (always runs, offline, ~100 ms):
  * citation check   - every [n] must point to a passage that exists
  * support check    - cross-encoder scores each sentence against the passages it cites
  * number check     - every number in a sentence (30, thirty, 16 months, Rs. 5,000, 18%) must
                       appear in the cited passages (or their title); catches the most dangerous kind
                       of error. List markers like "(1) ... (2)" and counting phrases like "all three
                       criteria" are not facts from a document, so they are not checked
  * withhold         - a sentence whose number is not in its source is taken out of the answer
LLM judge (optional): a *different* model from the one that wrote the answer re-checks each
claim (Gemini writes -> Groq checks, or the other way round).
"""
from __future__ import annotations

import re

from ..config import settings
from ..retrieval import models
from ..retrieval.parent import full_text

_UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                       "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()) if w != "_"}
_SCALE = {"hundred": 100, "thousand": 1000, "lakh": 100000, "million": 1000000, "crore": 10000000}
_NUMWORD = re.compile(r"\b((?:%s)(?:[\s-]+(?:and[\s-]+)?(?:%s))*)\b" % (
    "|".join(list(_UNITS) + list(_TENS) + list(_SCALE)), "|".join(list(_UNITS) + list(_TENS) + list(_SCALE))), re.I)
_DIGITS = re.compile(r"\d[\d,]*(?:\.\d+)?")
_CIT = re.compile(r"\[(\d+)\]")
_SCALED = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(hundred|thousand|lakh|million|crore|billion)s?\b", re.I)
# Urdu and Arabic digits, and the special hyphens some models write ("six\u2011month")
_EASTERN = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٬٫\u2010\u2011", "01234567890123456789,.--")
# "What are the six functions ...?": the answer may repeat "six". A yes/no question ("Is the minimum three
# directors?") gets no such pass, because repeating its number is a claim.
_WH = re.compile(r"\s*(?:what|which|who|when|where|why|how)\b", re.I)
_SENTENCE_END = r"(?<=[.!?])%s(?=[*_]*[A-Z\"(])|(?<=[۔؟])%s"      # %s: how much space to match
_ENUM = re.compile(r"(?<![\w)])\((\d{1,2})\)(?=\s)")
# "all three criteria", "these two steps": the writer counting its own points, not a number from a law
_COUNTING = re.compile(r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:\w+\s+)?(?:criteria|conditions|things|"
                       r"steps|points|tests|options|ways|parts|reasons|elements|requirements|factors|questions)\b", re.I)
_COUNT_OF = re.compile(r"\b(?:two|three|four|five|six|seven|eight|nine|ten)\s+(?=(?:%s|\d+)[\s-]+(?:day|week|month|year)s?\b)"
                       % "|".join(list(_UNITS) + list(_TENS)), re.I)      # "two six-month periods": only six is a fact
_ONE = re.compile(r"\b(?:no one|(?:any|some|every|each|this|that|which) one|one (?:of|or more|another|that|who|place))\b", re.I)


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


def _separate(phrase: str) -> list[str]:
    """"two six" (two six-month periods) is two numbers; "twenty one" and "one hundred and two" are one."""
    groups, prev = [[]], None
    for w in re.split(r"[\s-]+", phrase.lower()):
        if (w in _UNITS and prev in _UNITS) or (w in _TENS and (prev in _UNITS or prev in _TENS)):
            groups.append([])
        groups[-1].append(w)
        prev = w
    return [" ".join(g) for g in groups]


def _claim_text(sentence: str) -> str:
    """The sentence without the numbers that are not claims: list markers and counting phrases."""
    sentence = sentence.translate(_EASTERN)
    marks = [int(m) for m in _ENUM.findall(sentence)]
    if len(marks) > 1 and marks == list(range(1, len(marks) + 1)):      # "(1) free consent, (2) lawful object"
        sentence = _ENUM.sub(" ", sentence)
    return _ONE.sub(" ", _COUNT_OF.sub(" ", _COUNTING.sub(" ", sentence)))


def numbers_in(text: str) -> set[str]:
    out, text = set(), text.translate(_EASTERN)
    text = re.sub(r"(?<=\d)\s?M\b", " million", re.sub(r"(?<=\d)\s?[kK]\b", " thousand", text))      # "$50k", "$1 M"
    for n, unit in _SCALED.findall(text):                               # "2 million" is also "2,000,000"
        v = float(n.replace(",", "")) * {**_SCALE, "billion": 10 ** 9}[unit.lower()]
        if v == int(v):
            out.add(str(int(v)))
    text = _SCALED.sub(" ", text)
    for m in _DIGITS.findall(text):
        v = m.replace(",", "").rstrip(".")
        if v and len(v) <= 12:
            out.add(v.lstrip("0") or "0")
    for phrase in _NUMWORD.findall(text):
        for m in _separate(phrase):
            n = _words_to_int(m)
            if n is not None:
                out.add(str(n))
    return out


def _plain(text: str) -> str:
    text = re.sub(r"(?m)^\s*\|[\s:|-]+\|\s*$", "", text)             # the line under the header of a table
    text = re.sub(r"(?m)^\s*\|(.*)\|\s*$", lambda m: re.sub(r"\s*\|\s*", ", ", m[1].strip()), text)      # a row reads as one sentence
    text = re.sub(r"(?m)^\s*(?:[-*•]|\d+\.)\s+", "", text)          # bullets / numbered lists
    return re.sub(r"[*_#`]+", "", text)


def split_sentences(answer: str) -> list[str]:
    text = _plain(answer)
    parts = re.split(_SENTENCE_END % (r"\s+", r"\s*") + r"|\n+", text)
    return [p.strip() for p in parts if len(re.sub(_CIT, "", p).split()) >= 4]


def is_meta(sentence: str) -> bool:
    """Sentences that talk about the documents rather than state a fact need no support."""
    s = sentence.lower()
    return any(k in s for k in ("here is what the documents say", "could not find", "not covered", "do not mention", "does not mention",
                                "not in the documents", "passages do not", "documents do not", "not specified", "passages only", "documents only", "do not contain", "do not state", "does not contain", "not specifically", "do not address", "does not address"))


def _match_scores(sentence: str, pool: list[dict]) -> list[float]:
    """How well each cited passage backs the sentence. The text around a passage (parent context) counts as well,
    because the AI writer has read it; it is scored apart, so a long passage is never cut off by the model's limit."""
    if not pool:
        return []
    pieces = [(k, t) for k, p in enumerate(pool) for t in (p["text"], p.get("before"), p.get("after")) if t]
    best = [-99.0] * len(pool)
    for (k, _), sc in zip(pieces, models.rerank_scores(sentence, [t for _, t in pieces])):
        best[k] = max(best[k], sc)
    return best


def _trusted_sums(sums: list, passages: list[dict], given: set[str]) -> set[str]:
    """Results of the calculator whose inputs are all known: from the passages, the question or the founder."""
    known = given.union(*(numbers_in(full_text(p)) for p in passages)) | {"1", "12", "100"}
    def ok(i: str) -> bool:                       # 0.29 is a way to write the 29% of the law
        return (i.lstrip("0") or "0") in known or (i.startswith("0.") and f"{float(i) * 100:g}" in known)
    return {n for c in sums if all(map(ok, c.inputs)) for n in numbers_in(c.result)}


def verify_local(answer: str, passages: list[dict], question: str = "", profile: str = "", sums: list | tuple = ()) -> dict:
    own = numbers_in(profile)          # the founder's own figures, allowed only next to "your" ("your team of 4")
    worked_out = _trusted_sums(sums, passages, own | numbers_in(question)) if sums else set()
    if worked_out:                     # "20% of your 2,000,000": the figures that went into a trusted sum may be repeated
        worked_out |= {i for c in sums for i in c.inputs}
    asked = numbers_in(question) if _WH.match(question) else set()
    sentences = split_sentences(answer)
    results, n_cited = [], 0
    for s in sentences:
        cites = [int(c) for c in _CIT.findall(s)]
        valid = [c for c in cites if 1 <= c <= len(passages)]
        clean = _CIT.sub("", s).strip()
        if is_meta(clean):
            results.append({"sentence": clean, "citations": valid, "supported": True, "score": None,
                            "numbers_ok": True, "meta": True})
            continue
        if valid:
            n_cited += 1
        pool_ids = valid or list(range(1, len(passages) + 1))
        pool = [passages[i - 1] for i in pool_ids]
        scores = _match_scores(clean, pool)
        best = max(scores) if scores else -99.0
        best_p = pool_ids[scores.index(best)] if scores else None
        nums = numbers_in(_claim_text(clean)) - asked - worked_out - (own if re.search(r"\byour\b|آپ", clean, re.I) else set())
        # the title and section count too: "Companies Act, 2017" is often only in the title
        src_nums = set().union(*(numbers_in(f'{p.get("title") or ""} \n {p.get("section") or ""} \n {full_text(p)}')
                                 for p in pool)) if pool else set()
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


def withhold_wrong_numbers(answer: str, ver: dict) -> tuple[str, list[str]]:
    """Takes every sentence whose number is not in its cited source out of the answer.
    Returns the remaining answer and the removed sentences. The layout (bullets, headings) is kept."""
    bad = {re.sub(r"\W+", "", r["sentence"]).lower() for r in ver.get("sentences", [])
           if not r.get("meta") and not r["numbers_ok"]}
    if not bad:
        return answer, []
    lines, removed = [], []
    for line in answer.split("\n"):
        if line.lstrip().startswith("|"):                  # a table row stands or falls as a whole
            if re.sub(r"\W+", "", _CIT.sub("", _plain(line))).lower() in bad:
                removed.append(_CIT.sub("", _plain(line)).strip())
            else:
                lines.append(line)
            continue
        lead = re.match(r"\s*(?:(?:[-*•]|\d+\.)\s+|#+\s+)?", line).group()
        kept = []
        for part in re.split(_SENTENCE_END % (r"[*_]*\s+", r"\s*"), line[len(lead):]):
            key = re.sub(r"\W+", "", _CIT.sub("", _plain(part))).lower()
            if key and key in bad:
                removed.append(_CIT.sub("", _plain(part)).strip())
            elif part.strip():
                kept.append(part + ("**" if part.count("**") % 2 else ""))      # bold cut in half: close it
        if kept or not line.strip():
            lines.append(lead + " ".join(k.strip() for k in kept) if kept else line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip(), removed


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
