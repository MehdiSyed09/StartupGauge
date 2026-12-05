"""Checks that the local AI (Ollama + Qwen) works with StartupGauge, end to end.

    python -m scripts.test_local_ai           (Setup_StartupGauge.bat runs this at the end)

It asks 3 test questions and 1 out-of-scope question through the real pipeline with Gemini and Groq
switched off, so only the local model can write the answers. It prints, for each question, which model
answered, how long it took, whether the answer cites the documents and how many reference facts it
contains, and saves the result to eval/reports/local_ai_test.json.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.agents import orchestrator  # noqa: E402
from app.evaluation.runner import load_gold  # noqa: E402
from app.llm import providers  # noqa: E402
from app.llm.providers import CHAIN  # noqa: E402
from app.retrieval import models  # noqa: E402
from app.retrieval.index import INDEX  # noqa: E402
from app.store import db  # noqa: E402

IDS = ["g001", "g024", "g043", "u001"]


async def main() -> int:
    db.init_db(); INDEX.load(); models.embedder(); models.reranker(); orchestrator.MEMORY.load()
    providers.load_keys = lambda: {}                   # Gemini and Groq off: only the local model may answer
    ollama = next(p for p in CHAIN.providers if p.name == "ollama")
    if not ollama.available_locally():
        print("Ollama is not running. Start the Ollama app (or run Setup_StartupGauge.bat) and try again.")
        return 1
    gold = {g["id"]: g for g in load_gold()}
    rows = []
    for gid in IDS:
        g = gold[gid]
        t = time.time()
        r = await orchestrator.answer(g["question"], use_cache=False, log=False)
        secs = round(time.time() - t, 1)
        kf = orchestrator.key_fact_score(r["answer"], g.get("key_facts") or []) if g.get("answerable", True) else None
        row = {"id": gid, "question": g["question"], "provider": r["provider"], "model": r["model"], "seconds": secs,
               "cites_sources": "[" in r["answer"], "key_facts": kf, "refused": r["not_found"],
               "confidence": r["confidence_label"], "answer": r["answer"]}
        rows.append(row)
        print(f"\n{gid} ({secs} s, {r['provider']} {r['model'] or ''}) key facts {kf}, refused {r['not_found']}")
        print(r["answer"][:500])
    out = ROOT / "eval" / "reports" / "local_ai_test.json"
    out.write_text(json.dumps({"run_at": dt.datetime.now().isoformat(timespec="seconds"), "rows": rows}, indent=1,
                              ensure_ascii=False), encoding="utf-8")
    used = sum(1 for r in rows if r["provider"] == "ollama")
    print(f"\nLocal model wrote {used} of {len([r for r in rows if not r['refused']])} answers. Saved to {out.relative_to(ROOT)}.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
