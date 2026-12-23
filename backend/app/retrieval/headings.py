"""Section names worth showing. In a law the name comes from the statute map and is right. In a report or a brochure the PDF
gives no headings, and what the reader took for one is often the end of a sentence ("Board (PSEB) and will apply to the follo").
Such a name helps nobody in a citation, so it is left out and the page number speaks for itself."""
from __future__ import annotations

import re

_LAW = re.compile(r"\b(act|ordinance|rules|regulations?)\b", re.I)
_NUMBER = re.compile(r"^Section \d+[A-Z]* - ")
_LOOSE_END = re.compile(r"(?:[,;(&]|\b(?:a|an|the|of|to|and|or|by|in|on|for|with|that|which|is|are|was|as|from|at|been|be|has|have|their|its))$", re.I)
_SENTENCE = re.compile(r"\b(?:is|are|was|were|has|have|will|consistently|offers|provides|excels|boasts)\b", re.I)


def is_statute(title: str) -> bool:
    """A law or rules, whose sections can be read from the text."""
    return bool(_LAW.search(title))


def tidy(title: str, section: str | None, pages: int = 99) -> str:
    """The section name of a passage, or "" when it is a piece of a sentence. A one-page web article has real headings in
    sentence case; in longer PDFs only names written Like This are trusted."""
    s = (section or "").strip()
    if not s or is_statute(title):
        return s
    s = _NUMBER.sub("", s).strip()
    words = s.split()
    if not words or len(words) > 10 or not (s[0].isupper() or s[0].isdigit()) or _LOOSE_END.search(s) or _SENTENCE.search(s):
        return ""
    long = [w for w in words if len(w) > 3 and w[0].isalpha()]
    if pages > 3 and long and sum(w[0].isupper() for w in long) < 0.6 * len(long):
        return ""
    return s
