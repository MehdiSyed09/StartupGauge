"""Statistical evaluation: every answerable test question is answered by the local model twice
(with the retrieved passages, and from memory) and saved next to its reference answer.
Resumable: rows are appended to eval/experiments/stat_eval_rows.jsonl. Stats: scripts/stat_report.py"""
from __future__ import annotations
import json, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.evaluation.runner import load_gold, routed_retrieval  # noqa: E402
from app.llm import prompts  # noqa: E402
from app.llm.providers import parse_json  # noqa: E402

OUT = ROOT / "eval" / "experiments" / "stat_eval_rows.jsonl"
MEM = ROOT / "eval" / "experiments" / "stat_eval_memory.jsonl"


def main(gguf: str) -> None:
    from llama_cpp import Llama
    prompts.PASSAGE_CHARS = 1200
    llm = Llama(model_path=gguf, n_ctx=4096, n_threads=2, verbose=False, seed=0)

    def gen(system, user):
        t = time.time()
        r = llm.create_chat_completion(messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                                       temperature=0, max_tokens=320, response_format={"type": "json_object"})
        return r["choices"][0]["message"]["content"], round(time.time() - t, 1)

    class A:
        persona = "You are the StartupGauge assistant for Pakistani founders."
        covers = "Pakistani laws, taxes, standards, marketing and funding"

    from app.retrieval.index import INDEX
    INDEX.load()
    gold = [g for g in load_gold() if g.get("answerable", True)]
    # pass 1: with the retrieved passages (one pass, so the fixed rules stay in the model's prompt cache)
    done = {json.loads(l)["id"] for l in OUT.read_text(encoding="utf-8").splitlines()} if OUT.exists() else set()
    for g in gold:
        if g["id"] in done:
            continue
        ps, _ = routed_retrieval(g["question"])
        ps = ps[:3]
        assert ps, "no passages retrieved"
        sysm, usr = prompts.specialist(A, g["question"], ps, 1, None)
        raw_r, t_r = gen(sysm, usr)
        j = parse_json(raw_r) or {}
        row = {"id": g["id"], "question": g["question"], "reference": g.get("reference", ""), "key_facts": g.get("key_facts") or [],
               "answer_rag": str(j.get("answer", raw_r)), "not_found": bool(j.get("not_found")), "model": Path(gguf).name,
               "passages": [[p["doc_id"], p["page_start"]] for p in ps], "seconds_rag": t_r}
        with OUT.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(g["id"], t_r, flush=True)
    # pass 2: the same model from memory, no documents
    done = {json.loads(l)["id"] for l in MEM.read_text(encoding="utf-8").splitlines()} if MEM.exists() else set()
    for g in gold:
        if g["id"] in done:
            continue
        sysc, usc = prompts.closed_book(g["question"])
        raw_c, t_c = gen(sysc, usc)
        with MEM.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"id": g["id"], "answer_memory": str((parse_json(raw_c) or {}).get("answer", raw_c)), "seconds_memory": t_c}, ensure_ascii=False) + "\n")
        print("mem", g["id"], t_c, flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
