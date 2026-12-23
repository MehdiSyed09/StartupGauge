"""STATUTE MAP: where every numbered section of every law starts and ends.

A search passage knows only the section it STARTS in, but one passage often holds the end of one section and the whole of
the next. Citing that passage with its first section would name the wrong section of the law. This map is read from the
text itself ("29. Terminal equipment and approved installers.-(1) ...") when the index loads, and gives three things:

  section_at(passage, offset)   the section a sentence really stands in   -> correct citations
  find(doc_id, "29")            the full text of one section              -> "what does section 29 say?"
  references(text)              "under section 21"                        -> follow the pointer to the other section

No model and no AI call; the whole library takes about two seconds, once.
"""
from __future__ import annotations

import bisect
import re
from dataclasses import dataclass

from .headings import is_statute
from .index import INDEX

_DASH = "\u2014\u2013\u23af\u2015\u2500\u2012\uf0be"
# amendment footnotes look like sections ("3. Substituted by the Finance Act, 2014") and must not be read as one
_NOTE = r"(?:Ins|Subs|Omit|Added|Insert|Substitut|Amend|Rep\b|Rep\.|For |See |Cf|The (?:words?|figures?|comma|full|expression|original|proviso|sub|clause)|Clause|Section|Sub-|S\.)"
_START = r"(?:(?<=^)|(?<=[\s\[\]*.;:)\d]))(?<!\d\.)(?P<no>[1-9]\d{0,2}[A-Z]{0,3})\s?[.,]\s*\[?(?!" + _NOTE + r")(?P<title>[A-Z\"\u201c]"
# number, title, then the dash or "(1)" that opens the text of a section in Pakistani statutes: a sure sign
# (footnote digits and brackets may stand inside the title, but not the start of another heading)
_HEAD = re.compile(_START + r"(?:(?!\d\s?\.\s*\[?[A-Z])[^" + _DASH + r"_]){2,170}?)\s*(?:[.:,]?\s*(?:[" + _DASH + r"]|__|--|- -)|\.\s*-\s*(?=[\(A-Z\"\u201c])|[.:]?\s*(?=\(1\)))")
# number, short title, full stop, new sentence: only trusted where the number fits between two sure ones
_WEAK = re.compile(_START + r"[^.\d\[\]_" + _DASH + r"]{3,120})\.\s+(?=[A-Z\"\u201c\[])")
# where the numbered sections stop: what follows is a schedule, a form or a second law printed in the same file
_SCHEDULE = re.compile(r"(?:THE\s+)?(?:(?P<n>FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH|ELEVENTH|TWELFTH|THIRTEENTH)\s+)?"
                       r"SCHEDULE\b(?!S)")
# a second law in the same file: the rules made under the act
_RULES = re.compile(r"[Ii]n exercise of (?:the )?powers? conferred[^:]{0,350}?make the [Ff]ollowing [Rr]ules")
# tax rates stand in the divisions of a schedule: "Division II Rates of Tax for Companies The rates of tax imposed ..."
_DIVISION = re.compile(r"(?P<old>read as (?:follows?|under)\s*[:.;-]*\s*[\"\[(]*\s*)?\b(?P<no>Division [IVXL]+[A-Z]?)\s+"
                       r"(?P<title>(?!(?:substitut|insert|omit|add|read|of|in|to|and)\w*)[A-Z][^\d\[\]()\"]{5,110}?)"
                       r"(?=\s+(?:The |In |Where |Every |Person|TABLE|S\. ?No|Rate of collection|[A-Z]\. )|\s*[\d\[(])")
_REF = re.compile(r"\bsections?\s+(\d{1,3}[A-Z]{0,3})\b(?!\s*(?:of|,?\s*(?:the\s+)?[A-Z][a-z]+ (?:Act|Ordinance)))", re.I)


@dataclass(frozen=True)
class Section:
    doc_id: str
    no: str
    title: str
    start: int              # characters into the joined text of the document
    end: int
    page_start: int
    page_end: int
    first_idx: int          # the passage it starts in

    @property
    def label(self) -> str:
        if not self.title:
            return self.no
        return f"Section {self.no} - {self.title}" if self.no[0].isdigit() else f"{self.no} - {self.title}"


@dataclass
class Document:
    rows: list[dict]
    text: str
    starts: list[int]       # where each passage begins in `text`
    skips: list[int]        # characters at the start of the passage that repeat the end of the one before
    sections: list[Section]

    def at(self, pos: int) -> Section | None:
        k = bisect.bisect_right([s.start for s in self.sections], pos) - 1
        return self.sections[k] if k >= 0 and pos < self.sections[k].end else None


def _order(no: str) -> tuple[int, str]:
    m = re.match(r"(\d+)([A-Z]*)", no)
    return int(m[1]), m[2]


def _overlap(a: str, b: str, most: int = 900) -> int:
    """How many characters at the start of b repeat the end of a."""
    head = b[:40]
    at = a.rfind(head, max(0, len(a) - most)) if len(head) == 40 else -1
    while at >= 0:
        if b.startswith(a[at:]):
            return len(a) - at
        at = a.rfind(head, max(0, len(a) - most), at)
    return 0


def _chain(found: list[re.Match]) -> list[re.Match]:
    """The longest run of rising section numbers. Numbers inside schedules, forms and footnotes do not fit it and drop out."""
    keys = [_order(m["no"]) for m in found]
    tails: list[tuple] = []
    last: list[int] = []
    prev = [-1] * len(found)
    for i, k in enumerate(keys):
        at = bisect.bisect_left(tails, k)
        prev[i] = last[at - 1] if at else -1
        if at == len(tails):
            tails.append(k)
            last.append(i)
        else:
            tails[at], last[at] = k, i
    out, i = [], last[-1] if last else -1
    while i >= 0:
        out.append(found[i])
        i = prev[i]
    out = out[::-1]
    for n in range(max(1, len(out) - 5), len(out)):     # a lonely jump at the end (18, 19, 969) is not a section
        if _jumps(out[n - 1], out[n]):
            return out[:n]
    return out


def _jumps(a: re.Match, b: re.Match) -> bool:
    return _order(b["no"])[0] - _order(a["no"])[0] > 20


def _fill(sure: list[re.Match], weak: list[re.Match]) -> list[re.Match]:
    """Adds the weaker headings that stand between two sure ones, in place and in number."""
    if len(sure) < 4:
        return _chain(weak) if len(weak) > len(sure) else sure
    out, k = [], 0
    for a, b in zip([None, *sure], [*sure, None]):
        lo, hi = _order(a["no"]) if a else (0, ""), _order(b["no"]) if b else (_order(a["no"])[0] + 25, "")
        gap = []
        while k < len(weak) and (b is None or weak[k].start() < b.start()):
            if lo < _order(weak[k]["no"]) < hi and (a is None or weak[k].start() > a.end()):
                gap.append(weak[k])
            k += 1
        out += ([a] if a else []) + _chain(gap)
    return out


def _tidy(title: str) -> str:
    title = re.sub(r"\d{0,3}\[|\]", "", re.sub(r"\s+", " ", title))
    title = re.sub(r"\s+(?=[,.;])", "", title).strip(" .,:-\u2212")
    return title[:120]


def read_document(rows: list[dict]) -> Document:
    """rows: the passages of one document, in reading order."""
    parts, starts, skips, at, before = [], [], [], 0, ""
    for r in rows:
        skip = _overlap(before, r["text"]) if before else 0
        starts.append(at)
        skips.append(skip)
        parts.append(r["text"][skip:] + " ")
        at += len(r["text"]) - skip + 1
        before = r["text"]
    d = Document(rows, "".join(parts), starts, skips, [])
    chain = _fill(_chain(list(_HEAD.finditer(d.text))), list(_WEAK.finditer(d.text)))
    if len(chain) < 4:                                  # not a law with numbered sections
        return d
    marks = [(m.start("no"), m["no"], _tidy(m["title"])) for m in chain]
    # after the last section: the schedules, each under its own name
    seen, after = set(), marks[-1][0]
    rules = _RULES.search(d.text, after)
    if rules:
        marks.append((rules.start(), "Rules made under this law", ""))
    for m in _SCHEDULE.finditer(d.text, after, rules.start() if rules else len(d.text)):
        name = f"{m['n'].title()} Schedule" if m["n"] else "Schedule"
        if name not in seen:
            seen.add(name)
            marks.append((m.start(), name, ""))
    marks += _divisions(d.text, marks[len(chain):], after)
    marks.sort(key=lambda x: x[0])
    row_at = lambda pos: bisect.bisect_right(starts, pos) - 1  # noqa: E731
    for n, (start, no, title) in enumerate(marks):
        end = marks[n + 1][0] if n + 1 < len(marks) else len(d.text)
        if no[0].isdigit() and n == len(chain) - 1:     # the last section: never the whole rest of the file
            end = min(end, start + 4000)
        k = row_at(start)
        r = rows[k]
        late = start - starts[k] > len(r["text"]) / 2
        d.sections.append(Section(r["doc_id"], no, title, start, end, r["page_end"] if late else r["page_start"],
                                  rows[row_at(end - 1)]["page_end"], r.get("idx", k)))
    return d


def _divisions(text: str, schedules: list[tuple], after: int) -> list[tuple]:
    """The divisions inside the schedules. Amendment notes print the earlier division again under the same heading; that
    heading is used only when there is no other, and never called current or old: the notes do not show where they end."""
    found, notes = [], []
    for m in _DIVISION.finditer(text, after):
        inside = [name for at, name, _ in schedules if at <= m.start()]
        if inside and inside[-1] != "Rules made under this law":
            (notes if m["old"] else found).append((m.start("no"), f"{inside[-1]}, {m['no']}", _tidy(m["title"])))
    known = {(no, title.lower()) for _, no, title in found}
    return found + [n for n in notes if (n[1], n[2].lower()) not in known]


def relabel(title: str, rows: list[dict]) -> list[dict]:
    """Names every passage of a law after the section that fills most of it, and lists all its sections in the search
    header. A passage outside the numbered sections (footnotes, forms, a second law) gets no section: no name is better
    than a wrong one."""
    d = read_document(rows) if is_statute(title) else None
    if not d or not d.sections:
        return rows
    for r, start, skip in zip(rows, d.starts, d.skips):
        end = start + len(r["text"]) - skip
        inside = [(min(s.end, end) - max(s.start, start), s) for s in d.sections if s.start < end - 20 and s.end > start + 20]
        r["section"] = max(inside, key=lambda x: x[0])[1].label if inside else ""
        names = "; ".join(s.label for _, s in inside[:4])
        r["header"] = title + (f" | {names}" if names else "")
    return rows


class StatuteMap:
    def __init__(self):
        self.docs: dict[str, Document] = {}
        self._version = None

    def ready(self) -> "StatuteMap":
        if self._version != INDEX.version:
            by_doc: dict[str, list[dict]] = {}
            for r in INDEX.rows:
                if r.get("active") is not False:
                    by_doc.setdefault(r["doc_id"], []).append(r)
            self.docs = {d: read_document(rows) for d, rows in by_doc.items() if is_statute(rows[0]["title"])}
            self._version = INDEX.version
        return self

    def sections(self, doc_id: str) -> list[Section]:
        d = self.ready().docs.get(doc_id)
        return d.sections if d else []

    def find(self, doc_id: str, no: str) -> Section | None:
        return next((s for s in self.sections(doc_id) if s.no.upper() == no.upper()), None)

    def text(self, s: Section, limit: int = 6000) -> str:
        return self.docs[s.doc_id].text[s.start:s.end][:limit].strip()

    def section_at(self, p: dict, offset: int = 0) -> Section | None:
        """The section that the character `offset` of passage p stands in."""
        d = self.ready().docs.get(p["doc_id"])
        if not d or p.get("file_id"):
            return None
        at = bisect.bisect_left(d.rows, p["idx"], key=lambda r: r["idx"])
        if at >= len(d.rows) or d.rows[at]["idx"] != p["idx"]:
            return None
        return d.at(d.starts[at] + offset - d.skips[at])


STATUTES = StatuteMap()


def references(text: str) -> list[str]:
    """Section numbers the text points to within its own law, in order, without repeats."""
    return list(dict.fromkeys(m.group(1).upper() for m in _REF.finditer(text)))
