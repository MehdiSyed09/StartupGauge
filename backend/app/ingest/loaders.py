"""Step 1 of RAG - LOAD: turn PDF / TXT / HTML files into clean text, page by page."""
from __future__ import annotations

import re
from pathlib import Path

from pypdf import PdfReader

# Lines that repeat on every page and carry no meaning (headers, footers, page numbers)
_NOISE = [
    re.compile(r"(?i)^.*THE GAZETTE OF PAKISTAN.*$"),
    re.compile(r"(?i)^\s*page\s+\d+\s+of\s+\d+\s*$"),
    re.compile(r"^\s*[-\u2013]?\s*\d{1,4}\s*[-\u2013]?\s*$"),            # lone page numbers
    re.compile(r"^.{0,80}_{6,}\s*$"),                          # "Chapter X \u2013 Procedure______"
    re.compile(r"(?i)^\s*(www\.|https?://)\S+\s*$"),
]

_LIGATURES = {"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl", " ": " ",
              "\u2015": "\u2014", "‖": '"', "“": '"', "”": '"', "’": "'", "‘": "'", "­": ""}

_TOC_LINE = re.compile(r"^\s*\d{1,3}[A-Z]{0,3}\.?\s+\S.{0,100}$")


def clean_text(t: str) -> str:
    for a, b in _LIGATURES.items():
        t = t.replace(a, b)
    lines = []
    for ln in t.splitlines():
        if any(p.match(ln) for p in _NOISE):
            continue
        lines.append(ln.rstrip())
    t = "\n".join(lines)
    t = re.sub(r"(\w)-\n(\w)", r"\1\2", t)          # re-join words hyphenated across lines
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def is_toc_page(t: str) -> bool:
    """Table-of-contents pages list section titles only. They match many questions
    but answer none, so they are skipped (this was a source of wrong answers)."""
    lines = [l for l in t.splitlines() if l.strip()]
    if len(lines) < 12:
        return False
    numbered = sum(1 for l in lines if _TOC_LINE.match(l) and len(l.split()) <= 14)
    avg_words = sum(len(l.split()) for l in lines) / len(lines)
    head = t[:400].upper()
    if ("ARRANGEMENT OF SECTIONS" in head or "TABLE OF CONTENTS" in head or head.strip().startswith("CONTENTS")) \
            and numbered / len(lines) > 0.4:
        return True
    return numbered / len(lines) >= 0.65 and avg_words < 9


def _repeated_lines(texts: list[str]) -> set[str]:
    """Lines (headers/footers) that appear at the top or bottom of many pages."""
    if len(texts) < 5:
        return set()
    from collections import Counter
    c: Counter = Counter()
    for t in texts:
        ls = [re.sub(r"\d+", "#", l.strip()) for l in t.splitlines() if l.strip()]
        for l in set(ls[:3] + ls[-3:]):
            c[l] += 1
    return {l for l, n in c.items() if n >= max(3, 0.3 * len(texts)) and len(l) < 120}


def load_file(path: str | Path) -> list[dict]:
    """Return [{'page': n, 'text': str}] with TOC pages and running headers removed."""
    path = Path(path)
    pages: list[dict] = []
    if path.suffix.lower() == ".pdf":
        reader = PdfReader(str(path))
        raw_pages = []
        for p in reader.pages:
            try:
                raw_pages.append(clean_text(p.extract_text() or ""))
            except Exception:
                raw_pages.append("")
        rep = _repeated_lines(raw_pages)
        for i, t in enumerate(raw_pages, start=1):
            if rep:
                t = "\n".join(l for l in t.splitlines() if re.sub(r"\d+", "#", l.strip()) not in rep)
            if len(t.split()) < 15 or is_toc_page(t):
                continue
            pages.append({"page": i, "text": t})
    else:
        raw = path.read_text(encoding="utf-8", errors="ignore")
        if path.suffix.lower() in (".html", ".htm"):
            raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
            raw = re.sub(r"(?s)<[^>]+>", "\n", raw)
        pages.append({"page": 1, "text": clean_text(raw)})
    return pages
