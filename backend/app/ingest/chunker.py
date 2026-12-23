"""Step 2 of RAG - CHUNK: cut documents into small, self-contained passages.

Structure-aware: in laws, a chunk never mixes two sections, and every chunk
remembers its section ("Section 21 - Registered office of company") and pages.
For laws those section names are then corrected by retrieval/statutes.py, which reads
the document as a whole and is not fooled by footnotes, schedules or broken lines.
Each chunk also gets a short context header (document title + section) that is
embedded together with the text, so a passage that only says "within thirty
days" is still findable by "registered office Companies Act".
"""
from __future__ import annotations

import re

from ..config import settings
from ..retrieval.statutes import relabel

# "21. Registered office of company.\u2014(1) A company shall..."   /   "217. Agent's right of retainer. An agent may"
_SECTION = re.compile(
    r"^\s*(\d{1,3}[A-Z]{0,3})\.\s+([A-Z][^\n]{2,120}?)(?:\s*\.\s*[\u2014\u2013-]+|\s*[\u2014\u2013]+|\.\s+(?=[A-Z(])|\.\s*$)"
)
_GENERIC_HEAD = re.compile(r"^[A-Z][A-Za-z0-9&,'()/ \-\u2013:]{3,80}$")
_SENT_SPLIT = re.compile(r"(?<=[.;!?])\s+(?=[A-Z(\"0-9])")


def _sentences(text: str) -> list[str]:
    text = re.sub(r"\s*\n\s*", " ", text).strip()
    return [s.strip() for s in _SENT_SPLIT.split(text) if s.strip()]


def _segments(pages: list[dict], is_law: bool):
    """Yield (section_label, page, text) pieces, starting a new piece at every heading."""
    section = ""
    for p in pages:
        buf: list[str] = []
        for line in p["text"].splitlines():
            m = _SECTION.match(line) if is_law else None
            g = (not is_law and _GENERIC_HEAD.match(line.strip()) and len(line.split()) <= 10
                 and not line.strip().endswith("."))
            if m:
                if buf:
                    yield section, p["page"], "\n".join(buf), False
                    buf = []
                title = m.group(2).strip().rstrip(".-\u2014\u2013 ")
                section = f"Section {m.group(1)} - {title}"
                buf.append(line)
                yield section, p["page"], "", True          # marks a hard boundary
            elif g:
                if buf:
                    yield section, p["page"], "\n".join(buf), False
                    buf = []
                section = line.strip()
                buf.append(line)
            else:
                buf.append(line)
        if buf:
            yield section, p["page"], "\n".join(buf), False


def _is_law(doc: dict) -> bool:
    return doc.get("domain") in ("legal", "tax", "digital") or any(
        w in doc["title"] for w in ("Act", "Ordinance", "Regulations", "Rules", "Bill"))


def chunk_document(doc: dict, pages: list[dict]) -> list[dict]:
    """doc = manifest entry (id, title, domain). Returns chunk dicts.
    CHUNKING=semantic (default) cuts where the meaning changes; CHUNKING=fixed cuts every ~220 words."""
    if settings.chunking == "semantic":
        return _finish(doc, semantic_chunks(doc, pages))
    return _finish(doc, fixed_chunks(doc, pages))


def semantic_chunks(doc: dict, pages: list[dict]) -> list[dict]:
    """Semantic chunking: a new passage starts where the topic changes.

    1. Structure first: a passage never crosses a section heading (same rule as before).
    2. Inside a section, every sentence is embedded with the same multilingual model used for search.
    3. The meaning distance between neighbouring sentences is measured (each side averaged over 2 sentences so
       one odd sentence does not cause a cut). Where the distance is in the top 15% for that document, the topic
       has changed, so the passage ends there (if it already has at least SEMANTIC_MIN_WORDS words).
    4. A passage never grows past SEMANTIC_MAX_WORDS; if it must be cut inside one topic, the last sentence is
       repeated at the start of the next passage so a rule is not cut in half.
    """
    from ..retrieval import models          # imported here: the fixed chunker does not need the model
    import numpy as np

    items: list[tuple[str, int, str, bool]] = []          # (section, page, sentence, hard boundary before)
    pending_boundary = False
    for section, page, text, boundary in _segments(pages, _is_law(doc)):
        if boundary:
            pending_boundary = True
            continue
        for k, sent in enumerate(_sentences(text)):
            hard = pending_boundary or (items and items[-1][0] != section and k == 0)
            items.append((section, page, sent, bool(hard)))
            pending_boundary = False
    if not items:
        return []
    vecs = models.embed_passages([" ".join(it[2].split()[:64]) for it in items], batch_size=64)
    n = len(items)
    dist = np.zeros(n)                                   # dist[i]: change of meaning between sentence i-1 and i
    for i in range(1, n):
        left = vecs[max(0, i - 2):i].mean(axis=0)
        right = vecs[i:min(n, i + 2)].mean(axis=0)
        cos = float(left @ right / ((np.linalg.norm(left) * np.linalg.norm(right)) or 1.0))
        dist[i] = 1.0 - cos
    cut = float(np.percentile(dist[1:], settings.semantic_breakpoint_percentile)) if n > 2 else 1.0
    lo, hi = settings.semantic_min_words, settings.semantic_max_words

    chunks: list[dict] = []
    cur: list[tuple[str, int, str, bool]] = []
    words = 0

    def flush(carry: bool):
        nonlocal cur, words
        if words >= 25:
            chunks.append({"section": next((c[0] for c in reversed(cur) if c[0]), ""), "page_start": cur[0][1],
                           "page_end": cur[-1][1], "text": " ".join(c[2] for c in cur)})
        last = cur[-1] if (carry and cur and len(cur[-1][2].split()) <= 60) else None
        cur = [last] if last else []
        words = len(last[2].split()) if last else 0

    for i, it in enumerate(items):
        w = len(it[2].split())
        if cur and it[3]:
            flush(carry=False)                           # section heading: always a new passage
        elif cur and words >= lo and dist[i] >= cut:
            flush(carry=False)                           # meaning changed: new passage
        elif cur and words + w > hi:
            flush(carry=True)                            # too long: cut, keep one sentence of context
        cur.append(it)
        words += w
    flush(carry=False)
    return chunks


def fixed_chunks(doc: dict, pages: list[dict]) -> list[dict]:
    """Fixed-size chunking (the earlier method): about CHUNK_WORDS words, CHUNK_OVERLAP_WORDS shared."""
    size, overlap = settings.chunk_words, settings.chunk_overlap_words
    is_law = _is_law(doc)
    chunks: list[dict] = []
    cur: list[str] = []
    cur_words = 0
    cur_section = ""
    page_start = page_end = None

    def flush(carry: bool):
        nonlocal cur, cur_words, page_start
        if cur_words >= 25:
            chunks.append({"section": cur_section, "page_start": page_start, "page_end": page_end,
                           "text": " ".join(cur)})
        if carry and cur_words >= 25:
            tail = " ".join(cur).split()[-overlap:]
            cur, cur_words = [" ".join(tail)], len(tail)
        else:
            cur, cur_words = [], 0
        page_start = page_end

    for section, page, text, boundary in _segments(pages, is_law):
        if boundary or (section != cur_section and cur_words >= size // 2):
            flush(carry=False)
            cur_section = section
            page_start = page
        cur_section = section or cur_section
        for s in _sentences(text):
            w = len(s.split())
            if page_start is None:
                page_start = page
            if cur_words + w > size and cur_words > 0:
                page_end = page_end or page
                flush(carry=True)
                page_start = page
            if w > size * 1.5:                       # very long run-on "sentence": hard split
                words = s.split()
                for i in range(0, len(words), size):
                    cur.append(" ".join(words[i:i + size]))
                    cur_words += len(words[i:i + size])
                    page_end = page
                    if cur_words >= size:
                        flush(carry=True)
                        page_start = page
                continue
            cur.append(s)
            cur_words += w
            page_end = page
    flush(carry=False)
    return chunks


def _finish(doc: dict, chunks: list[dict]) -> list[dict]:
    out = []
    for n, c in enumerate(chunks):
        header = doc["title"] + (f" | {c['section']}" if c["section"] else "")
        out.append({
            "chunk_id": f"{doc['id']}:{n:05d}",
            "doc_id": doc["id"],
            "title": doc["title"],
            "domain": doc["domain"],
            "domains": doc.get("domains", [doc["domain"]]),
            "section": c["section"],
            "page_start": c["page_start"] or 1,
            "page_end": c["page_end"] or c["page_start"] or 1,
            "text": c["text"],
            "header": header,
        })
    return relabel(doc["title"], out)          # laws: the section names are read again from the whole text
