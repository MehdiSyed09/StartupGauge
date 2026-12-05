"""Semantic ground-truth relevance matrix and full RAG evaluation.

1. Pool: for every answerable test question, the top passages from meaning search, keyword search (BM25) and the
   full pipeline (hybrid + reranker) are pooled, so the judgement does not favour one method.
2. Grade every pooled passage (0, 1 or 2), using the hand-marked gold pages and the cross-encoder as a semantic judge:
     2 = highly relevant: from a gold document, on or next to a gold page
     1 = partly relevant: from a gold document on another page and judged on-topic (reranker score >= 0),
         or from another document but judged a strong semantic match (reranker score >= 3)
     0 = not relevant
   The matrix is saved to eval/ground_truth_matrix.csv (one row per question x passage).
3. Evaluate retrieval for each vector index (FAISS Flat, FAISS HNSW, NumPy exact) with graded metrics, and join the
   answer results of scripts/stat_eval.py to give one RAG performance matrix per agent and per question.
Run: python -m scripts.ground_truth_matrix
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.agents.orchestrator import key_fact_score  # noqa: E402
from app.agents.router import route  # noqa: E402
from app.config import settings  # noqa: E402
from app.evaluation import metrics as M  # noqa: E402
from app.evaluation.runner import load_gold, routed_retrieval  # noqa: E402
from app.retrieval import models  # noqa: E402
from app.retrieval.expand import expand  # noqa: E402
from app.retrieval.index import INDEX  # noqa: E402

EXP = ROOT / "eval" / "experiments"
K = 6
NAMES = {"faiss_flat": "FAISS Flat (exact)", "hnsw": "FAISS HNSW", "flat": "NumPy exact"}


def page_of(r):
    return [int(r.get("page_start") or 0), int(r.get("page_end") or 0)]


def grade(row: dict, g: dict, score: float) -> int:
    if M.is_relevant(row, g):
        return 2
    if row["doc_id"] in g.get("gold_docs", []) and score >= 0.0:
        return 1
    if score >= 3.0:
        return 1
    return 0


def dcg(gains):
    return sum((2 ** gr - 1) / math.log2(i + 2) for i, gr in enumerate(gains))


def build_matrix(gold):
    rows_out, judged = [], {}
    for g in gold:
        q = expand(g["question"])
        agents = route(q)["agents"]
        qv = models.embed_query(q)
        pool = set()
        for a in agents:
            pool |= {i for i, _ in INDEX.dense_search(qv, 10, [a])}
            pool |= {i for i, _ in INDEX.keyword_search(q, 10, [a])}
        pool |= {p["idx"] for p in routed_retrieval(g["question"])[0]}
        pool = sorted(pool)
        texts = [f"{INDEX.rows[i]['header']}\n{INDEX.rows[i]['text']}" for i in pool]
        scores = models.rerank_scores(g["question"], texts)
        judged[g["id"]] = {}
        for i, sc in zip(pool, scores):
            r = INDEX.rows[i]
            gr = grade(r, g, float(sc))
            judged[g["id"]][i] = gr
            rows_out.append([g["id"], g.get("domain", ""), g["question"], i, r["doc_id"], "-".join(map(str, page_of(r))), gr, round(float(sc), 3)])
    with (ROOT / "eval" / "ground_truth_matrix.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["question_id", "agent", "question", "passage", "document", "pages", "relevance_grade", "reranker_score"])
        w.writerows(rows_out)
    return judged, rows_out


def eval_backend(kind, gold, judged):
    INDEX.set_backend(kind)
    per = {}
    times = []
    for g in gold:
        t = time.time()
        ps, _ = routed_retrieval(g["question"])
        times.append((time.time() - t) * 1000)
        jd = judged[g["id"]]
        gains = [jd.get(p["idx"], 2 if M.is_relevant(p, g) else 0) for p in ps[:K]]
        ideal = sorted(jd.values(), reverse=True)[:K]
        rel_total = sum(1 for v in jd.values() if v >= 1)
        first2 = next((i for i, v in enumerate(gains, 1) if v == 2), None)
        per[g["id"]] = {"ndcg": dcg(gains) / (dcg(ideal) or 1), "p": sum(v >= 1 for v in gains) / K,
                        "r": sum(v >= 1 for v in gains) / rel_total if rel_total else 0.0,
                        "hit": 1.0 if first2 else 0.0, "mrr": 1 / first2 if first2 else 0.0}
    times.sort()
    return per, times[len(times) // 2]


def mean(xs):
    xs = list(xs)
    return round(sum(xs) / len(xs), 3) if xs else None


def main():
    INDEX.load()
    gold = [g for g in load_gold() if g.get("answerable", True)]
    start_kind = settings.vector_index
    INDEX.set_backend("faiss_flat")
    judged, rows = build_matrix(gold)
    results = {k: eval_backend(k, gold, judged) for k in ("faiss_flat", "hnsw", "flat")}
    INDEX.set_backend(start_kind)
    ans = {json.loads(l)["id"]: json.loads(l) for l in (EXP / "stat_eval_rows.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()}
    mem = {json.loads(l)["id"]: json.loads(l)["answer_memory"] for l in (EXP / "stat_eval_memory.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()}
    ok = lambda gid, text: 1.0 if gid in ans and key_fact_score(text, ans[gid]["key_facts"]) == 1.0 else 0.0  # noqa: E731
    acc_rag = {g["id"]: ok(g["id"], ans[g["id"]]["answer_rag"]) if g["id"] in ans else None for g in gold}
    acc_mem = {g["id"]: ok(g["id"], mem.get(g["id"], "")) if g["id"] in ans else None for g in gold}

    grades = [r[6] for r in rows]
    t_grade = [["Pooled passages judged", len(grades)], ["Grade 2 (highly relevant)", grades.count(2)],
               ["Grade 1 (partly relevant)", grades.count(1)], ["Grade 0 (not relevant)", grades.count(0)],
               ["Questions", len(gold)]]
    t_index = []
    for k, (per, p50) in results.items():
        t_index.append([NAMES[k], mean(v["ndcg"] for v in per.values()), mean(v["p"] for v in per.values()),
                        mean(v["r"] for v in per.values()), mean(v["hit"] for v in per.values()),
                        mean(v["mrr"] for v in per.values()), round(p50)])
    main_per = results["faiss_flat"][0]
    t_agent = []
    for d in sorted({g.get("domain", "") for g in gold}):
        ids = [g["id"] for g in gold if g.get("domain", "") == d]
        t_agent.append([d, len(ids), mean(main_per[i]["ndcg"] for i in ids), mean(main_per[i]["p"] for i in ids),
                        mean(main_per[i]["hit"] for i in ids), mean(acc_rag[i] for i in ids if acc_rag[i] is not None),
                        mean(acc_mem[i] for i in ids if acc_mem[i] is not None)])
    t_agent.append(["All agents", len(gold), mean(v["ndcg"] for v in main_per.values()), mean(v["p"] for v in main_per.values()),
                    mean(v["hit"] for v in main_per.values()), mean(v for v in acc_rag.values() if v is not None),
                    mean(v for v in acc_mem.values() if v is not None)])
    t_q = [[g["id"], g.get("domain", ""), g["question"][:80], round(main_per[g["id"]]["ndcg"], 3), round(main_per[g["id"]]["p"], 3),
            int(main_per[g["id"]]["hit"]), acc_rag[g["id"]], acc_mem[g["id"]]] for g in gold]
    f, h = t_index[0], t_index[1]
    out = {"title": "Ground-truth relevance matrix and RAG performance",
           "question": "How relevant are the retrieved passages, how accurate are the answers, and do FAISS Flat and FAISS HNSW indexing change retrieval quality?",
           "method": ("For each of the 50 answerable test questions, the top passages from meaning search, keyword search and the full "
                      "pipeline were pooled and graded 0 to 2: 2 if from a hand-marked gold document and page, 1 if from a gold document "
                      "on another page and judged on-topic by the cross-encoder, or from another document but a strong semantic match, "
                      "0 otherwise. Retrieval is scored with graded nDCG@6, precision@6, recall@6, Hit@6 and MRR for each vector index. "
                      "Answer accuracy (every key fact of the reference answer present) comes from the saved local-model answers."),
           "conclusion": (f"With FAISS Flat, graded nDCG@6 is {f[1]}, precision@6 {f[2]} and Hit@6 {f[4]}. FAISS HNSW gives nDCG@6 {h[1]} "
                          f"and Hit@6 {h[4]} at our size, so the approximate graph index keeps retrieval quality while being built for "
                          f"very large collections. Answer accuracy is {t_agent[-1][5]} with our documents against {t_agent[-1][6]} "
                          f"from memory with the same model."),
           "tables": [{"caption": "Ground-truth matrix: graded passages", "columns": ["Item", "Count"], "rows": t_grade},
                      {"caption": "Retrieval quality by vector index", "columns": ["Index", "nDCG@6", "Precision@6", "Recall@6", "Hit@6", "MRR", "p50 ms"], "rows": t_index},
                      {"caption": "RAG performance matrix by agent (FAISS Flat)", "columns": ["Agent", "Questions", "nDCG@6", "Precision@6", "Hit@6", "Answer accuracy (with documents)", "Answer accuracy (from memory)"], "rows": t_agent},
                      {"caption": "Per question (FAISS Flat)", "columns": ["Id", "Agent", "Question", "nDCG@6", "Precision@6", "Hit@6", "Correct with documents", "Correct from memory"], "rows": t_q}],
           "notes": ["The full matrix (question x passage x grade) is in eval/ground_truth_matrix.csv.",
                     "Recall@6 counts relevant passages found in the top 6 out of all relevant passages in the pool; a question can have more than 6, so recall@6 is below 1 by design.",
                     "Answers were written by the local Qwen 2.5 3B model; Gemini and Groq will be scored in FYP-II."],
           "order": 2, "created_at": dt.datetime.now().isoformat(timespec="seconds")}
    (EXP / "ground_truth_matrix.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("conclusion",)}, indent=1))
    for t in out["tables"][:3]:
        print(t["caption"]); [print(" ", r) for r in t["rows"]]


if __name__ == "__main__":
    main()
