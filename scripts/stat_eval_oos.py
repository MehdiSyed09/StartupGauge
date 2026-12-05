"""Out-of-scope questions for the statistics: did the system refuse (evidence gate, then the model), and did the
same model refuse when answering from memory? Output: eval/experiments/stat_eval_oos.jsonl"""
from __future__ import annotations
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.evaluation.runner import load_gold, routed_retrieval  # noqa: E402
from app.llm import prompts  # noqa: E402
from app.llm.providers import parse_json  # noqa: E402
from llama_cpp import Llama  # noqa: E402

prompts.PASSAGE_CHARS = 1200
llm = Llama(model_path=sys.argv[1], n_ctx=4096, n_threads=2, verbose=False, seed=0)
gen = lambda s, u: llm.create_chat_completion(messages=[{"role": "system", "content": s}, {"role": "user", "content": u}], temperature=0,
                                              max_tokens=320, response_format={"type": "json_object"})["choices"][0]["message"]["content"]


class A:
    persona = "You are the StartupGauge assistant for Pakistani founders."
    covers = "Pakistani laws, taxes, standards, marketing and funding"


from app.retrieval.index import INDEX  # noqa: E402
INDEX.load()
rep = json.loads(sorted((ROOT / "eval" / "reports").glob("eval_*.json"))[-1].read_text(encoding="utf-8"))
gate = {r["id"]: bool(r["abstained"]) for r in rep["rows"]}
out = ROOT / "eval" / "experiments" / "stat_eval_oos.jsonl"
out.write_text("")
for g in [g for g in load_gold() if not g.get("answerable", True)]:
    row = {"id": g["id"], "question": g["question"], "gate_refused": gate[g["id"]], "answer_rag": "", "refused_rag": gate[g["id"]]}
    if not gate[g["id"]]:                      # passed the evidence gate: the model sees the passages
        ps, _ = routed_retrieval(g["question"])
        s, u = prompts.specialist(A, g["question"], ps[:3], 1, None)
        raw = gen(s, u); j = parse_json(raw) or {}
        row["answer_rag"] = str(j.get("answer", raw)); row["refused_rag"] = bool(j.get("not_found"))
    s, u = prompts.closed_book(g["question"])
    raw = gen(s, u)
    row["answer_memory"] = str((parse_json(raw) or {}).get("answer", raw))
    with out.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(g["id"], row["refused_rag"], flush=True)
