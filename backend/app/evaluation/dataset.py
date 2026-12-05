"""Growing the test set over time.

Sources of new test questions (all land in `gold_candidates` as *pending*; a team member
approves them in the Evaluation page so wrong "gold" answers never enter the test set):
  1. feedback   - a user marks an answer helpful (good example) or not helpful (hard case)
  2. synthetic  - when a document is added / weekly, an LLM writes questions from random
                  passages of the least-tested documents (only with an API key)
  3. manual     - typed in the Evaluation page
"""
from __future__ import annotations

import json
import random
from pathlib import Path

from sqlalchemy import insert, select, update

from ..config import settings
from ..llm.providers import CHAIN, parse_json
from ..retrieval.index import INDEX
from ..store import db

GOLD = Path(settings.eval_dir) / "gold.jsonl"


def add_candidate(source: str, question: str, answer: str = "", doc_ids: list | None = None,
                  key_facts: list | None = None, query_log_id: int | None = None) -> int:
    with db.engine().begin() as c:
        exists = c.execute(select(db.gold_candidates.c.id).where(db.gold_candidates.c.question == question)).first()
        if exists:
            return exists.id
        return c.execute(insert(db.gold_candidates).values(
            created_at=db.now(), source=source, question=question, answer=answer, doc_ids=doc_ids or [],
            key_facts=key_facts or [], status="pending", query_log_id=query_log_id)).inserted_primary_key[0]


def list_candidates(status: str = "pending") -> list[dict]:
    with db.engine().connect() as c:
        rs = c.execute(select(db.gold_candidates).where(db.gold_candidates.c.status == status)
                       .order_by(db.gold_candidates.c.id.desc())).all()
    return [dict(r._mapping) for r in rs]


def approve(cid: int, edits: dict) -> dict:
    with db.engine().begin() as c:
        r = c.execute(select(db.gold_candidates).where(db.gold_candidates.c.id == cid)).first()
        if not r:
            raise KeyError(cid)
        cand = dict(r._mapping)
        cand.update({k: v for k, v in edits.items() if v is not None})
        gold = [json.loads(l) for l in GOLD.read_text(encoding="utf-8").splitlines() if l.strip()] if GOLD.exists() else []
        new_id = f"g{len(gold) + 1:03d}"
        while any(g["id"] == new_id for g in gold):
            new_id = f"g{int(new_id[1:]) + 1:03d}"
        doc_ids = cand.get("doc_ids") or []
        domain = cand.get("domain") or next((d["domain"] for d in INDEX.documents if d["doc_id"] in doc_ids), None)
        entry = {"id": new_id, "question": cand["question"], "domain": domain,
                 "answerable": cand.get("answerable", True), "gold_docs": doc_ids,
                 "gold_pages": cand.get("gold_pages") or [], "key_facts": cand.get("key_facts") or [],
                 "reference": cand.get("answer", ""), "source": cand["source"], "added": db.now()[:10]}
        with GOLD.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        c.execute(update(db.gold_candidates).where(db.gold_candidates.c.id == cid).values(status="approved"))
    return entry


def reject(cid: int) -> None:
    with db.engine().begin() as c:
        c.execute(update(db.gold_candidates).where(db.gold_candidates.c.id == cid).values(status="rejected"))


async def synthesize_for_least_covered(n_docs: int = 3, per_doc: int = 2) -> int:
    """Ask an LLM to write test questions for the documents that have the fewest."""
    if not CHAIN.configured():
        return 0
    gold = [json.loads(l) for l in GOLD.read_text(encoding="utf-8").splitlines() if l.strip()] if GOLD.exists() else []
    cover = {d["doc_id"]: 0 for d in INDEX.documents}
    for g in gold:
        for d in g.get("gold_docs", []):
            if d in cover:
                cover[d] += 1
    targets = sorted(cover, key=lambda d: (cover[d], d))[:n_docs]
    made = 0
    rnd = random.Random(len(gold))
    for doc_id in targets:
        rows = [r for r in INDEX.rows if r["doc_id"] == doc_id and len(r["text"].split()) > 80]
        for r in rnd.sample(rows, min(per_doc, len(rows))):
            system = ("Write ONE question a startup founder could ask that is answered by this passage, plus the "
                      "answer and 1-3 short key facts copied exactly from the passage. "
                      'Return ONLY JSON: {"question": "...", "answer": "...", "key_facts": ["...", "..."]}')
            try:
                res = await CHAIN.generate(system, f"{r['header']}\n{r['text']}")
                d = parse_json(res.text)
                add_candidate("synthetic", d["question"], d.get("answer", ""), [doc_id],
                              [[k] for k in d.get("key_facts", [])])
                made += 1
            except Exception:  # noqa: BLE001
                continue
    return made
