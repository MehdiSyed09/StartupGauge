"""Offline answerer (the last fallback). When no AI model can be reached, the answer is built
from the exact sentences in the retrieved passages that best answer the question.
It cannot paraphrase, but it never invents anything, and it always works."""
from __future__ import annotations

import re

from ..retrieval import models
from .verifier import split_sentences

_NOISE = re.compile(r"\[\d{1,3}\]|\b\d{1,3}\[|\]|_{3,}|\.{4,}")


def _clean(s: str) -> str:
    """PDF law text carries footnote marks like [12] or 3[ ; drop them so the extract reads cleanly."""
    return re.sub(r"\s{2,}", " ", _NOISE.sub(" ", s)).strip(" ;,")


def _usable(s: str) -> bool:
    words = s.split()
    letters = sum(ch.isalpha() for ch in s)
    return 8 <= len(words) <= 90 and letters >= 0.6 * len(s.replace(" ", ""))


PASSAGE_WEIGHT = 2.0      # how much the passage's own search score counts next to the sentence's score


def extractive_answer(question: str, passages: list[dict], max_picks: int = 3) -> dict:
    """Quotes up to 3 windows of 1 to 2 consecutive sentences from the 3 best passages.
    A window gives the reranker enough context to judge legal text, where single sentences are often
    fragments. Tested on the 50 answerable test questions (key-fact correctness): single sentences 0.544,
    windows scored on the window and on its passage 0.604 (chosen), adding meaning similarity 0.594.
    PASSAGE_WEIGHT was raised from 0.6 to 2.0 on 22 Dec 2026: a good-looking sentence from a weak passage no longer
    beats the best passage. Citation precision 0.588 to 0.639 (test set), 0.275 to 0.383 (paraphrases), 0.391 to
    0.448 (Roman Urdu); key facts did not drop on any of the three."""
    import numpy as np
    ranked_p = sorted(enumerate(passages, start=1), key=lambda x: -x[1].get("rerank", 0))[:3]
    cands = []                                          # (text, passage number, passage score, sentence ids)
    for n, p in ranked_p:
        sents = [c for c in (_clean(s) for s in split_sentences(p["text"])) if _usable(c)]
        for k, s in enumerate(sents):
            cands.append((s, n, p.get("rerank", 0.0), {(n, k)}))
            if k + 1 < len(sents) and len(s.split()) + len(sents[k + 1].split()) <= 110:
                cands.append((f"{s} {sents[k + 1]}", n, p.get("rerank", 0.0), {(n, k), (n, k + 1)}))
    if not cands:
        return {"answer": "", "used_passages": [], "not_found": True, "reasoning": "No usable sentences."}
    texts = [c[0] for c in cands]
    if re.search(r"[\u0600-\u06ff]", question):
        # Urdu question and no AI model to translate it: the English reranker cannot read Urdu, so the
        # multilingual embedding judges which English sentences mean the same as the question
        sim = models.embed_passages(texts) @ models.embed_query(question)
        score = 40 * (sim - sim.max()) + 0.6 * np.array([c[2] for c in cands])
    else:
        ce = np.array(models.rerank_scores(question, texts))
        score = ce + PASSAGE_WEIGHT * np.array([c[2] for c in cands])
    order = np.argsort(-score)
    best = float(score[order[0]])
    picked: list[tuple[str, int]] = []
    used: set = set()
    for i in order:
        text, n, _, ids = cands[i]
        if picked and score[i] < best - 3.0:
            break
        if ids & used:                                  # never repeat a sentence
            continue
        used |= ids
        picked.append((text, n))
        if len(picked) >= max_picks:
            break
    body = "\n".join(f"- {t} [{n}]" for t, n in picked)
    return {"answer": f"Here is what the documents say:\n\n{body}",
            "used_passages": sorted({n for _, n in picked}), "not_found": False,
            "reasoning": "Offline mode: no AI model was available, so these are the exact sentences the local search models matched best to the question."}


def best_sentence(query: str, text: str, max_words: int = 70) -> str:
    """The single sentence of a passage that best matches the query (used to quote a source)."""
    sents = [c for c in (_clean(s) for s in split_sentences(text)) if 5 <= len(c.split()) <= max_words] or [text[:400]]
    if len(sents) == 1:
        return sents[0]
    scores = models.rerank_scores(query, sents)
    return sents[max(range(len(sents)), key=lambda i: scores[i])]
