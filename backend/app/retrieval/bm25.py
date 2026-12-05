"""Keyword search (BM25). Finds exact terms that meaning-based search can miss:
section numbers, "PSEB", "NTN", "16 months", Urdu-English legal terms, etc."""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

_TOKEN = re.compile(r"[a-z0-9]+")
STOP = set("""a an the of and or to in on for by with as at from is are was were be been this that
these those it its into any such shall may which who whom whose what when where how than then
there their them they he she his her not no all each other under upon within without if do does
""".split())


def tokenize(text: str) -> list[str]:
    toks = _TOKEN.findall(text.lower())
    return [t[:-1] if len(t) > 4 and t.endswith("s") and not t.endswith("ss") else t
            for t in toks if t not in STOP]


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.4, b: float = 0.75):
        self.k1, self.b = k1, b
        self.n = len(docs)
        self.doc_len = []
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for i, d in enumerate(docs):
            tf = Counter(tokenize(d))
            self.doc_len.append(sum(tf.values()))
            for t, c in tf.items():
                self.postings[t].append((i, c))
        self.avgdl = (sum(self.doc_len) / self.n) if self.n else 1.0
        self.idf = {t: math.log(1 + (self.n - len(p) + 0.5) / (len(p) + 0.5)) for t, p in self.postings.items()}

    def search(self, query: str, k: int, allowed: set[int] | None = None) -> list[tuple[int, float]]:
        scores: dict[int, float] = defaultdict(float)
        for t in set(tokenize(query)):
            if t not in self.postings:
                continue
            idf = self.idf[t]
            for i, c in self.postings[t]:
                if allowed is not None and i not in allowed:
                    continue
                dl = self.doc_len[i]
                scores[i] += idf * c * (self.k1 + 1) / (c + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
        return sorted(scores.items(), key=lambda x: (-x[1], x[0]))[:k]
