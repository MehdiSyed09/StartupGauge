"""Run the evaluation from the command line (also used by Windows Task Scheduler).

    python -m scripts.run_eval                    # full run (uses the AI keys if set)
    python -m scripts.run_eval --retrieval-only   # retriever metrics only, no AI calls
    python -m scripts.run_eval --limit 10
    python -m scripts.run_eval --gate             # fails (exit code 1) when a score drops below eval/baseline.json
    python -m scripts.run_eval --sample 18 --local-only --trigger local-qwen   # local model only, 18 questions
"""
import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.agents import orchestrator  # noqa: E402
from app.evaluation import runner  # noqa: E402
from app.retrieval import models  # noqa: E402
from app.retrieval.index import INDEX  # noqa: E402
from app.store import db  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--retrieval-only", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--sample", type=int, default=None, help="N questions spread over all agents (quick runs)")
    ap.add_argument("--local-only", action="store_true", help="switch Gemini and Groq off: test the local model")
    ap.add_argument("--trigger", default="cli")
    ap.add_argument("--delay", type=float, default=2.0, help="seconds between questions (free-tier limits)")
    ap.add_argument("--gate", action="store_true", help="exit with an error if a score is below eval/baseline.json")
    a = ap.parse_args()
    db.init_db()
    INDEX.load()
    models.embedder()
    models.reranker()
    orchestrator.MEMORY.load()
    if a.local_only:
        from app.llm import providers
        providers.load_keys = lambda: {}
    rep = asyncio.run(runner.run_eval(a.trigger, a.limit, a.retrieval_only, a.delay, sample=a.sample))
    print(json.dumps(rep["metrics"], indent=2))
    print(f"\nSaved as evaluation run #{rep['id']} (see the Evaluation page or eval/reports/).")
    from app.evaluation import monitor
    g = monitor.gate(rep["metrics"])
    print("\nQuality gate:", "PASSED" if g["passed"] else "FAILED")
    for c in g["checks"]:
        print(f"  {'ok  ' if c['ok'] else 'LOW '} {c['metric']:28} {c['value']}  (minimum {c['min']})")
    if a.gate and not g["passed"]:
        sys.exit(1)
