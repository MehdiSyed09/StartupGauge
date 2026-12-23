"""Builds eval/compound.jsonl: 40 two-part questions, each made by joining two questions of the hand-checked test set.
No new facts and no new labels: the correct pages and key facts are the ones already in eval/gold.jsonl.

    python -m scripts.make_compound_set
"""
from __future__ import annotations

import json
from pathlib import Path

from backend.app.config import settings

JOINS = ["{a}, and {b}?", "{A}? {B}?", "{a} and also {b}?", "{A}? Also, {b}?"]


def main() -> None:
    d = Path(settings.eval_dir)
    gold = [json.loads(x) for x in (d / "gold.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    gold = [g for g in gold if g.get("answerable", True)]
    out = []
    for i in range(40):
        a, b = gold[i], gold[(i + 17) % len(gold)]
        qa, qb = a["question"].rstrip("? "), b["question"].rstrip("? ")
        low = qb if qb.split()[0].isupper() else qb[0].lower() + qb[1:]
        q = JOINS[i % 4].format(a=qa, A=qa, b=low, B=qb)
        out.append({"id": f"c{i + 1:03d}", "question": q, "parts": [a["id"], b["id"]], "domains": [a["domain"], b["domain"]]})
    (d / "compound.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in out) + "\n", encoding="utf-8")
    print(len(out), "questions written")


if __name__ == "__main__":
    main()
