"""Everything about the WORDS of an answer: house style, fixed replies, and where in a source a sentence comes from."""
from __future__ import annotations

import math
import re

URDU = re.compile(r"[\u0600-\u06ff]")
CITATION = re.compile(r"\[(\d+)\]")
TIME_WORDS = re.compile(r"\b(latest|current(ly)?|today|now|this (year|month)|new(est)?|recent(ly)?|updated?|20(2[4-9]|3\d)|"
                        r"abhi|aaj|naya|nayi|taaza)\b|تازہ|نیا|موجودہ", re.I)
_EMOJI = re.compile("[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F02F]")

GUARD_TEXT = ("I can only help with questions about starting and running a business in Pakistan, answered from "
              "StartupGauge's documents. I can't change my instructions. Please ask your question in a normal way.")
NOT_FOUND_TEXT = ("I could not find this in StartupGauge's verified documents, so I won't guess. "
                  "Try rephrasing, or ask about a specific law, tax or topic.")
WITHHELD_TEXT = ("I found related passages, but numbers in the drafted answer did not match them, so I have not shown it. "
                 "Open \"Why this answer?\" to read the passages, or ask the question in another way.")
WITHHELD_TEXT_UR = ("متعلقہ اقتباسات مل گئے ہیں، مگر تیار کیے گئے جواب کے اعداد ان سے میل نہیں کھاتے تھے، اس لیے جواب نہیں دکھایا گیا۔ "
                    "اقتباسات پڑھنے کے لیے \"Why this answer?\" کھولیں، یا سوال دوسرے انداز میں پوچھیں۔")
# questions one answer cannot cover well: the page offers a deep research report for them
BROAD = re.compile(r"\b(?:(?:every|all|everything|complete list|full list|checklist)\b.*\b(?:need|require\w*|registrations?|licen[cs]es?|taxes|laws|steps|"
                   r"permits?|approvals?)|what do i need (?:to|before|for)|from start to finish|step by step guide)\b", re.I)


def clean_output(text: str) -> str:
    """House style for every answer: no em dashes, no emojis, citations always written as [n]."""
    text = re.sub(r"\s*\u3010\s*(\d+)[^\u3011]*\u3011", r" [\1]", text)      # 【1】 or 【1†L3】 (gpt-oss style)
    text = re.sub(r"\[(\d+)\u2020[^\]]*\]", r"[\1]", text)                     # [1†source]
    text = re.sub(r"\[(\d+(?:\s*,\s*\d+)+)\]", lambda m: "".join(f"[{n.strip()}]" for n in m[1].split(",")), text)   # [1, 2]
    for dash in ("\u2014", "\u2015", "\u23af", "\u2e3a", "\u2e3b"):     # em dash and look-alikes from PDFs
        text = text.replace(f" {dash} ", ", ").replace(f"{dash}(", " (").replace(dash, ", ")
    text = text.replace("\u2013", "-").replace(".,", ".").replace(" ,", ",")
    text = re.sub(r"\b(the|The) (?:provided |given |numbered )?passages\b(?! \[)", r"\1 documents", text)
    text = re.sub(r"(?<=\w) +\.(?=\s|$)", ".", text)          # "company ." from PDF text -> "company."
    return _EMOJI.sub("", text)


def closest_titles(passages: list[dict], n: int = 3) -> list[str]:
    return list(dict.fromkeys(p["title"] for p in passages))[:n]


def key_fact_score(answer: str, key_facts: list) -> float:
    """Share of the reference key facts present in an answer. A key fact is a list of
    acceptable spellings, e.g. ["thirty days", "30 days"]."""
    if not key_facts:
        return 0.0
    norm = lambda t: re.sub(r"\s*-\s*", "-", re.sub(r"\s+", " ", t.lower()))   # PDF text: "twenty -one" -> "twenty-one"
    a = " " + norm(answer) + " "
    hit = sum(any(norm(alt) in a for alt in (fact if isinstance(fact, list) else [fact])) for fact in key_facts)
    return round(hit / len(key_facts), 3)


_WORD = re.compile(r"[a-z0-9]+")
_COMMON = set("the a an of to in on for and or is are be by with that this it as at from any such shall may you your not must can will "
              "has have if which who was were been its their there they than under into".split())


def evidence_spans(text: str, claims: list[str]) -> list[list[int]]:
    """Where in a source the answer comes from: for each sentence citing it, the source sentence sharing most words.
    Shown highlighted on the answer card, so checking a citation takes seconds."""
    sents = [(m.start(), m.end(), set(_WORD.findall(m.group().lower())) - _COMMON)
             for m in re.finditer(r"[^.;\n]+(?:\.(?=\d)[^.;\n]+)*[.;]?", text) if len(m.group().split()) >= 4]
    out = set()
    for c in claims:
        words = set(_WORD.findall(c.lower())) - _COMMON
        if not words or not sents:
            continue
        a, b, w = max(sents, key=lambda s: len(words & s[2]) / math.sqrt(len(s[2]) or 1))
        if len(words & w) >= 3:
            while a < b and text[a].isspace():
                a += 1
            out.add((a, b))
    return [list(x) for x in sorted(out)]
