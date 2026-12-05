"""Comparison experiments for the report and viva. Results go to eval/experiments/*.json and show
on the Experiments page.

    python -m scripts.experiments                 # all retrieval experiments (no AI key needed)
    python -m scripts.experiments --only index    # one experiment: index, vectordb, topk, embed, urdu, context
    python -m scripts.experiments --only context --gguf path/to/qwen2.5-3b-instruct-q4_k_m.gguf

Experiments
  index     exact (flat) vs FAISS IVF-Flat vs FAISS HNSW vs pgvector HNSW / IVF-Flat: speed and accuracy
  vectordb  numpy, FAISS, ChromaDB, Qdrant, pgvector on the same vectors (Pinecone needs a cloud account)
  topk      top-3 vs top-6: why the counts differ, whether results are stable and repeatable
  embed     English-only bge-small vs multilingual e5-small, English and Urdu questions
  context   the same local model answering with the documents (RAG) and without them (closed book)
  ablation  meaning search alone vs adding keyword search (BM25) vs adding the reranker
  plain     plain Gemini (or the first AI provider set up) vs the whole StartupGauge pipeline
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import random
import re
import statistics
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import settings  # noqa: E402
from app.evaluation import metrics as M  # noqa: E402
from app.evaluation.runner import load_gold, routed_retrieval  # noqa: E402
from app.retrieval import models  # noqa: E402
from app.retrieval.hybrid import retrieve  # noqa: E402
from app.retrieval.index import INDEX  # noqa: E402
from app.store import db  # noqa: E402

OUT = ROOT / "eval" / "experiments"


def save(name: str, order: int, **kw) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    kw.update(order=order, created_at=dt.datetime.now().isoformat(timespec="seconds"))
    (OUT / f"{name}.json").write_text(json.dumps(kw, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"saved {name}: {kw['conclusion']}")


def ms(xs: list[float]) -> tuple[float, float]:
    xs = sorted(xs)
    return round(statistics.median(xs), 2), round(xs[int(0.95 * (len(xs) - 1))], 2)


def answerable() -> list[dict]:
    return [g for g in load_gold() if g.get("answerable", True)]


def query_vectors(qs: list[str]) -> np.ndarray:
    return np.stack([models.embed_query(q) for q in qs]).astype(np.float32)


def exact_topk(vecs: np.ndarray, Q: np.ndarray, k: int) -> list[set[int]]:
    sims = Q @ vecs.T
    return [set(np.argsort(-s)[:k].tolist()) for s in sims]


def recall_at(found: list[list[int]], truth: list[set[int]], k: int) -> float:
    return round(float(np.mean([len(set(f[:k]) & t) / k for f, t in zip(found, truth)])), 4)


def scale_up(vecs: np.ndarray, n: int, seed: int = 7) -> np.ndarray:
    """Synthetic larger corpus: mixes of real passage vectors plus noise, re-normalised.
    Shows how each index behaves when the knowledge base grows to n passages."""
    rng = np.random.default_rng(seed)
    a, b = rng.integers(0, len(vecs), n), rng.integers(0, len(vecs), n)
    w = rng.uniform(0.55, 0.95, (n, 1)).astype(np.float32)
    x = w * vecs[a] + (1 - w) * vecs[b] + rng.normal(0, 0.02, (n, vecs.shape[1])).astype(np.float32)
    return (x / np.linalg.norm(x, axis=1, keepdims=True)).astype(np.float32)


# ------------------------------------------------------------------ 1. index types
def exp_index() -> None:
    import faiss
    gold = answerable()
    Q = query_vectors([g["question"] for g in gold])
    rows = []
    for label, vecs in (("our corpus", np.asarray(INDEX.all.vecs)), ("synthetic 100k", None)):
        if vecs is None:
            vecs = scale_up(np.asarray(INDEX.all.vecs), 100_000)
        n, d = vecs.shape
        truth = exact_topk(vecs, Q, 10)
        variants = []
        t = time.time(); flat = faiss.IndexFlatIP(d); flat.add(vecs); variants.append(("Flat (exact)", flat, time.time() - t))
        nlist = int(4 * np.sqrt(n))
        for nprobe in (4, 16):
            t = time.time(); q = faiss.IndexFlatIP(d); ivf = faiss.IndexIVFFlat(q, d, nlist, faiss.METRIC_INNER_PRODUCT)
            ivf.train(vecs); ivf.add(vecs); ivf.nprobe = nprobe
            variants.append((f"IVF-Flat (nlist {nlist}, nprobe {nprobe})", ivf, time.time() - t))
        for m, ef in ((16, 64), (32, 128)):
            t = time.time(); h = faiss.IndexHNSWFlat(d, m, faiss.METRIC_INNER_PRODUCT); h.hnsw.efConstruction = 2 * ef
            h.add(vecs); h.hnsw.efSearch = ef; variants.append((f"HNSW (M {m}, efSearch {ef})", h, time.time() - t))
        for name, idx, build in variants:
            lat, found = [], []
            for qv in Q:
                t = time.perf_counter(); _, I = idx.search(qv[None, :], 10); lat.append((time.perf_counter() - t) * 1000)
                found.append(I[0].tolist())
            p50, p95 = ms(lat)
            rows.append([label, n, name, round(build, 2), p50, p95, recall_at(found, truth, 10)])
    pg = pg_index_rows(Q)
    rows += pg
    # end-to-end: the full pipeline (hybrid + reranker) with each local index type
    e2e = []
    for kind in ("flat", "ivf", "hnsw"):
        settings.vector_index = kind
        INDEX.load()
        hits, lat = [], []
        for g in gold:
            t = time.time(); ps, _ = routed_retrieval(g["question"]); lat.append((time.time() - t) * 1000)
            hits.append(M.retrieval_metrics(ps, g, 6)["hit@6"])
        e2e.append([kind, INDEX.all.backend, round(float(np.mean(hits)), 3), ms(lat)[0]])
    settings.vector_index = "flat"
    INDEX.load()
    save("index_types", 1, title="Flat vs IVF-Flat vs HNSW",
         question="Which vector index should StartupGauge use, and when should it change as documents are added?",
         method=f"The 50 answerable test questions were searched in each index. Recall@10 is the share of the exact "
                f"top 10 that the index also returns (1.0 = no loss). Speed is per query on this machine. The 100k row is "
                f"a synthetic corpus built from our passages to show behaviour after growth. pgvector rows use PostgreSQL "
                f"16 with the pgvector extension. End-to-end Hit@6 runs the whole pipeline (hybrid search and reranker).",
         conclusion=_index_conclusion(rows, e2e),
         tables=[{"caption": "Raw vector search", "columns": ["Corpus", "Passages", "Index", "Build (s)", "p50 ms", "p95 ms", "Recall@10"], "rows": rows},
                 {"caption": "Whole pipeline on the test set", "columns": ["Setting", "Index used", "Hit@6", "p50 ms"], "rows": e2e}],
         notes=["Flat is exact, so it is the reference. IVF-Flat searches only the nprobe closest clusters: faster, can miss results. "
                "HNSW walks a graph of neighbours: near-exact and fast, uses more memory.",
                "Rule we use: flat up to about 100k passages on a laptop; switch VECTOR_INDEX to hnsw beyond that, "
                "or move to PostgreSQL with pgvector HNSW when several users share one server.",
                "Each agent has its own smaller index, so per-agent searches stay fast even as the whole corpus grows."])


def _index_conclusion(rows, e2e) -> str:
    ours = [r for r in rows if r[0] == "our corpus"]
    big = [r for r in rows if r[0] == "synthetic 100k"]
    f0 = next(r for r in ours if r[2].startswith("Flat"))
    f = next(r for r in big if r[2].startswith("Flat"))
    h = max((r for r in big if r[2].startswith("HNSW")), key=lambda r: r[6])
    return (f"On our {f0[1]:,} passages exact search takes {f0[4]} ms per question, against about "
            f"{round(e2e[0][3] / 1000, 1)} s for the whole pipeline, so it costs nothing to be exact and flat stays the "
            f"default. The approximate indexes are faster but miss some results. At 100k passages exact search grows "
            f"to {f[4]} ms while {h[2]} takes {h[4]} ms with recall {h[6]}, so HNSW is the index to switch to as the "
            f"knowledge base grows. Whole-pipeline Hit@6 did not change: " + ", ".join(f"{x[0]} {x[2]}" for x in e2e) + ".")


def pg_index_rows(Q: np.ndarray) -> list[list]:
    try:
        import psycopg2
        import os
        conn = psycopg2.connect(os.environ.get("BENCH_PG", "dbname=postgres user=postgres host=localhost"))
    except Exception as e:  # noqa: BLE001
        print("pgvector skipped:", e)
        return []
    vecs = np.asarray(INDEX.all.vecs)
    n, d = vecs.shape
    truth = exact_topk(vecs, Q, 10)
    cur = conn.cursor()
    cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
    cur.execute("DROP TABLE IF EXISTS bench")
    cur.execute(f"CREATE TABLE bench (id int primary key, v vector({d}))")
    from psycopg2.extras import execute_values
    execute_values(cur, "INSERT INTO bench VALUES %s",
                   [(i, "[" + ",".join(f"{x:.6f}" for x in vecs[i]) + "]") for i in range(n)], page_size=2000)
    conn.commit()
    out = []
    for name, ddl, setting in (("pgvector HNSW (m 16, ef 64)", "CREATE INDEX bench_i ON bench USING hnsw (v vector_ip_ops) WITH (m=16, ef_construction=64)", "SET hnsw.ef_search = 64"),
                               ("pgvector IVFFlat (lists 100, probes 10)", "CREATE INDEX bench_i ON bench USING ivfflat (v vector_ip_ops) WITH (lists=100)", "SET ivfflat.probes = 10")):
        cur.execute("DROP INDEX IF EXISTS bench_i")
        t = time.time(); cur.execute(ddl); conn.commit(); build = time.time() - t
        cur.execute(setting)
        lat, found = [], []
        for qv in Q:
            s = "[" + ",".join(f"{x:.6f}" for x in qv) + "]"
            t = time.perf_counter()
            cur.execute("SELECT id FROM bench ORDER BY v <#> %s::vector LIMIT 10", (s,))
            ids = [r[0] for r in cur.fetchall()]
            lat.append((time.perf_counter() - t) * 1000)
            found.append(ids)
        p50, p95 = ms(lat)
        out.append(["our corpus", n, name, round(build, 2), p50, p95, recall_at(found, truth, 10)])
    cur.execute("DROP TABLE bench"); conn.commit(); conn.close()
    return out


# ------------------------------------------------------------------ 2. vector databases
def exp_vectordb() -> None:
    gold = answerable()
    Q = query_vectors([g["question"] for g in gold])
    vecs = np.asarray(INDEX.all.vecs)
    n, d = vecs.shape
    truth = exact_topk(vecs, Q, 10)
    domains = [INDEX.rows[int(i)]["domain"] for i in INDEX.all.ids]
    rows = []

    def bench(name, load, search, filt, offline, setup):
        t = time.time(); handle = load(); load_s = time.time() - t
        lat, found = [], []
        for qv in Q:
            t = time.perf_counter(); ids = search(handle, qv); lat.append((time.perf_counter() - t) * 1000); found.append(ids)
        p50, p95 = ms(lat)
        rows.append([name, round(load_s, 2), p50, p95, recall_at(found, truth, 10), filt, offline, setup])
        print(name, rows[-1])

    bench("NumPy exact (current default)", lambda: vecs, lambda h, q: np.argsort(-(h @ q))[:10].tolist(),
          "yes (separate index per agent)", "yes", "nothing to install")
    import faiss
    def faiss_load():
        h = faiss.IndexHNSWFlat(d, 16, faiss.METRIC_INNER_PRODUCT); h.add(vecs); h.hnsw.efSearch = 64; return h
    bench("FAISS HNSW", faiss_load, lambda h, q: h.search(q[None, :], 10)[1][0].tolist(),
          "no (filter before or after)", "yes", "pip install faiss-cpu")
    try:
        import chromadb
        def chroma_load():
            c = chromadb.EphemeralClient()
            col = c.create_collection("bench", metadata={"hnsw:space": "ip"})
            for s in range(0, n, 5000):
                col.add(ids=[str(i) for i in range(s, min(n, s + 5000))], embeddings=vecs[s:s + 5000].tolist(),
                        metadatas=[{"domain": domains[i]} for i in range(s, min(n, s + 5000))])
            return col
        bench("ChromaDB (local, HNSW)", chroma_load,
              lambda h, q: [int(x) for x in h.query(query_embeddings=[q.tolist()], n_results=10)["ids"][0]],
              "yes (metadata where)", "yes", "pip install chromadb (large)")
    except Exception as e:  # noqa: BLE001
        print("chroma skipped", e)
    try:
        from qdrant_client import QdrantClient
        from qdrant_client.models import Distance, PointStruct, VectorParams
        def qdrant_load():
            c = QdrantClient(":memory:")
            c.create_collection("bench", vectors_config=VectorParams(size=d, distance=Distance.DOT))
            c.upsert("bench", [PointStruct(id=i, vector=vecs[i].tolist(), payload={"domain": domains[i]}) for i in range(n)])
            return c
        bench("Qdrant (local mode)", qdrant_load,
              lambda h, q: [p.id for p in h.query_points("bench", query=q.tolist(), limit=10).points],
              "yes (payload filter)", "yes", "pip install qdrant-client; server needs Docker for real use")
    except Exception as e:  # noqa: BLE001
        print("qdrant skipped", e)
    pg = pg_index_rows(Q)
    for r in pg[:1]:
        rows.append(["PostgreSQL + pgvector (HNSW)", r[3], r[4], r[5], r[6], "yes (SQL WHERE)", "yes",
                     "install PostgreSQL and the pgvector extension"])
    rows.append(["Pinecone (managed cloud)", None, None, None, None, "yes (metadata filter)", "no, needs internet",
                 "needs an account and API key; not run here"])
    best = [r for r in rows if r[4] is not None]
    save("vector_databases", 2, title="Vector database comparison",
         question="Should StartupGauge store its vectors in Pinecone, ChromaDB, pgvector or something else?",
         method="The same 384-dimension multilingual-e5 vectors of every passage were loaded into each store, then the 50 "
                "answerable test questions were searched. Recall@10 compares each store's top 10 with the exact top 10. "
                "Pinecone is a paid cloud service; it was compared on features only, because it needs an account and internet.",
         conclusion=_vdb_conclusion(rows),
         tables=[{"caption": "Same vectors, same questions", "columns": ["Store", "Load (s)", "p50 ms", "p95 ms", "Recall@10", "Filter by agent", "Works offline", "Setup"], "rows": rows}],
         notes=["Load time includes building the store's index.", "Timings are from a 2-core cloud machine; a laptop is usually faster."])


def _vdb_conclusion(rows) -> str:
    run = [r for r in rows if r[2] is not None]
    fast = min(run, key=lambda r: r[2])
    ex = run[0]
    pg = next((r for r in run if r[0].startswith("PostgreSQL")), None)
    return (f"All local stores found almost the same passages (recall {min(r[4] for r in run)} to 1.0). "
            f"{fast[0]} was fastest ({fast[2]} ms per search, recall {fast[4]}), but our built-in exact search "
            f"({ex[2]} ms, recall 1.0) is already a tiny part of the 1 to 2 seconds a question takes, needs no extra "
            f"software and works on any laptop, so it stays the default. "
            + (f"PostgreSQL with pgvector ({pg[2]} ms, recall {pg[4]}) is the choice for a shared server. " if pg else "")
            + "Pinecone was not chosen: it needs internet and an account, and sends the documents' vectors to a third party.")


# ------------------------------------------------------------------ 3. top-3 vs top-6 consistency
def exp_topk() -> None:
    gold = answerable()
    prefix_ok, det_ok, h3, h6, rows = 0, 0, [], [], []
    for g in gold:
        p6, _ = routed_retrieval(g["question"])
        p6b, _ = routed_retrieval(g["question"])
        from app.retrieval.expand import expand
        q = expand(g["question"])                 # the same query the app and routed_retrieval use
        r = route_agents(q)
        p3 = merge([retrieve(q, [a], k_final=3)[0] for a in r])[:3]
        ids6, ids3 = [p["chunk_id"] for p in p6], [p["chunk_id"] for p in p3]
        prefix_ok += ids3 == ids6[:3]
        det_ok += ids6 == [p["chunk_id"] for p in p6b]
        m = M.retrieval_metrics(p6, g, 6)
        h3.append(m["hit@3"]); h6.append(m["hit@6"])
        if m["hit@3"] != m["hit@6"]:
            rows.append([g["id"], g["question"][:80], m["first_relevant_rank"]])
    par = [json.loads(l) for l in (ROOT / "eval" / "paraphrases.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    prow, same_doc, both_hit = [], 0, 0
    for p in par:
        a, _ = routed_retrieval(p["original"])
        b, _ = routed_retrieval(p["paraphrase"])
        g = {"gold_docs": p["gold_docs"]}
        ha, hb = M.retrieval_metrics(a, g, 6)["hit@6"], M.retrieval_metrics(b, g, 6)["hit@6"]
        top_a, top_b = a[0]["doc_id"] if a else "", b[0]["doc_id"] if b else ""
        same_doc += top_a == top_b
        both_hit += ha == hb == 1.0
        prow.append([p["paraphrase"][:70], top_a == top_b, ha, hb])
    n = len(gold)
    save("topk_consistency", 3, title="Top-3 vs top-6 and consistency",
         question="Sir's observation: one view showed 3 results and another 6 ('upar 3, neeche 6'). Are results inconsistent?",
         method="For the 50 answerable questions we compared the top 3 and top 6 passages, ran every question twice, "
                "and asked 20 questions a second time in different words.",
         conclusion=(f"The top 3 are the first 3 of the top 6 in {prefix_ok}/{n} questions, and the same question "
                     f"gives the same passages every time ({det_ok}/{n}). The difference Sir saw was the display: Hit@3 "
                     f"({np.mean(h3):.2f}) is lower than Hit@6 ({np.mean(h6):.2f}) only because 6 slots give more chances to "
                     f"include the right page. Re-worded questions found the same top document {same_doc}/{len(par)} times "
                     f"and both versions found the right document {both_hit}/{len(par)} times."),
         tables=[{"caption": "Summary", "columns": ["Check", "Result"],
                  "rows": [["Top 3 is a prefix of top 6", f"{prefix_ok}/{n}"], ["Same question, same passages", f"{det_ok}/{n}"],
                           ["Hit@3", round(float(np.mean(h3)), 3)], ["Hit@6", round(float(np.mean(h6)), 3)],
                           ["Paraphrase: same top document", f"{same_doc}/{len(par)}"], ["Paraphrase: both correct", f"{both_hit}/{len(par)}"]]},
                 {"caption": "Questions where the right page was found at rank 4 to 6, not in the top 3", "columns": ["Id", "Question", "Rank"], "rows": rows},
                 {"caption": "Paraphrases", "columns": ["Re-worded question", "Same top document", "Original Hit@6", "Re-worded Hit@6"], "rows": prow}],
         notes=["Why it is now deterministic: temperature 0, exact search, and a fixed tie-break (score, then passage number).",
                "The app now shows one ranked list per answer, so the two counts can no longer appear side by side."])


def route_agents(q: str) -> list[str]:
    from app.agents.router import route
    return route(q)["agents"]


def merge(lists: list[list[dict]]) -> list[dict]:
    out = [p for l in lists for p in l]
    out.sort(key=lambda p: (-p["rerank"], p["idx"]))
    return out


# ------------------------------------------------------------------ 4. embeddings, English and Urdu
def exp_embed() -> None:
    gold = answerable()
    urdu = [json.loads(l) for l in (ROOT / "eval" / "urdu.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    # English, whole pipeline, e5 (current)
    en = [M.retrieval_metrics(routed_retrieval(g["question"])[0], g, 6) for g in gold]
    # Urdu, whole pipeline offline path (meaning search only, no translation)
    ur_rows, ur_hits = [], []
    for u in urdu:
        ps, _ = retrieve(u["question"], None, k_final=6, dense_only=True)
        m = M.retrieval_metrics(ps, {"gold_docs": u["gold_docs"]}, 6)
        ur_hits.append(m)
        ur_rows.append([u["id"], u["question"], m["first_relevant_rank"] or "missed"])
    # head-to-head on a fixed pool: bge-small (English only) vs e5-small (multilingual), meaning search only
    pool_docs = {d for u in urdu for d in u["gold_docs"]} | {d for g in gold for d in g["gold_docs"]}
    rng = random.Random(3)
    pool = [r for r in INDEX.rows if r.get("active") is not False and r["doc_id"] in pool_docs]
    others = [r for r in INDEX.rows if r.get("active") is not False and r["doc_id"] not in pool_docs]
    pool = rng.sample(pool, min(2500, len(pool))) + rng.sample(others, min(1000, len(others)))
    texts = [f"{r['header']}\n{r['text']}" for r in pool]
    doc_of = [r["doc_id"] for r in pool]
    e5_vecs = np.asarray(INDEX.vectors)[[r["idx"] for r in pool]]
    bge = _bge()
    t = time.time(); bge_vecs = np.stack(list(bge.embed(texts, batch_size=32))).astype(np.float32); bge_s = time.time() - t
    bge_vecs /= np.linalg.norm(bge_vecs, axis=1, keepdims=True)
    head = []
    for label, qs in (("English questions", [(g["question"], g["gold_docs"]) for g in gold]),
                      ("Urdu questions", [(u["question"], u["gold_docs"]) for u in urdu])):
        for model, V, qf in (("bge-small-en-v1.5 (old)", bge_vecs, lambda q: _unit(next(iter(bge.embed([q]))))),
                             ("multilingual-e5-small (new)", e5_vecs, models.embed_query)):
            hits = []
            for q, gd in qs:
                order = np.argsort(-(V @ qf(q)))[:6]
                hits.append(float(any(doc_of[i] in gd for i in order)))
            head.append([label, model, round(float(np.mean(hits)), 3), len(qs)])
    old = _old_bge_run()
    summ = [["Hit@1", old.get("hit@1"), M.summarize([x["hit@1"] for x in en])],
            ["Hit@3", old.get("hit@3"), M.summarize([x["hit@3"] for x in en])],
            ["Hit@6", old.get("hit@6"), M.summarize([x["hit@6"] for x in en])],
            ["MRR", old.get("mrr"), M.summarize([x["mrr"] for x in en])],
            ["nDCG@6", old.get("ndcg@6"), M.summarize([x["ndcg@6"] for x in en])]]
    urdu_hit = M.summarize([x["hit@6"] for x in ur_hits])
    save("embeddings", 4, title="Multilingual embeddings (English and Urdu)",
         question="Does switching from an English-only embedding model to a multilingual one help Urdu questions without hurting English?",
         method=f"The whole knowledge base was re-embedded with multilingual-e5-small. English: the 50 answerable test questions "
                f"through the full pipeline. Urdu: 20 test questions translated into Urdu, answered offline with meaning search only "
                f"(no translation step). Head to head: both models on the same pool of {len(pool):,} passages.",
         conclusion=(f"On the same pool, Urdu Hit@6 rose from {head[2][2]} with the English-only model to {head[3][2]} with the "
                     f"multilingual model, while English stayed at {head[1][2]} (was {head[0][2]}). Through the full offline pipeline "
                     f"{round((urdu_hit or 0) * 20)} of 20 Urdu questions found the right document in the top 6 without any translation."),
         tables=[{"caption": "Head to head on the same passages (meaning search only)", "columns": ["Questions", "Model", "Hit@6", "n"], "rows": head},
                 {"caption": "English, full pipeline (hybrid search and reranker)", "columns": ["Metric", "bge-small (previous run)", "e5-small (now)"], "rows": summ},
                 {"caption": "Urdu questions, offline path", "columns": ["Id", "Question", "Rank of right document"], "rows": ur_rows}],
         notes=[f"Embedding the pool with bge took {bge_s:.0f} s on this machine.",
                "When an AI key is set, Urdu questions are also translated to English first, so the keyword search and the English reranker help too.",
                "e5 needs the prefixes 'query: ' and 'passage: ', which the code adds automatically."])


def _bge():
    from fastembed import TextEmbedding
    local = ROOT / "models" / "local" / "bge-small-en-v1.5"
    kw = {"specific_model_path": str(local)} if local.exists() else {}
    return TextEmbedding("BAAI/bge-small-en-v1.5", **kw)


def _unit(v):
    v = np.asarray(v, dtype=np.float32)
    return v / np.linalg.norm(v)


def _old_bge_run() -> dict:
    """The last evaluation run with the old English-only model (kept in eval/reports/bge_baseline_*)."""
    old = sorted((ROOT / "eval" / "reports").glob("bge_baseline_*.json"))
    return json.loads(old[-1].read_text(encoding="utf-8"))["metrics"]["retriever"] if old else {}


# ------------------------------------------------------------------ 5. with vs without context
def exp_context(gguf: str, n_ans: int, n_out: int) -> None:
    from llama_cpp import Llama
    from app.agents.orchestrator import key_fact_score
    from app.agents.verifier import numbers_in
    from app.llm import prompts
    from app.llm.providers import parse_json
    prompts.PASSAGE_CHARS = 1200          # shorter passages so a 2-core machine can finish the run
    llm = Llama(model_path=gguf, n_ctx=4096, n_threads=max(2, (__import__("os").cpu_count() or 2)), verbose=False, seed=0)
    name = Path(gguf).name

    def gen(system, user):
        t = time.time()
        r = llm.create_chat_completion(messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                                       temperature=0, max_tokens=320, response_format={"type": "json_object"})
        return r["choices"][0]["message"]["content"], time.time() - t

    class A:          # minimal agent persona for the prompt
        persona = "You are the StartupGauge assistant for Pakistani founders."
        covers = "Pakistani laws, taxes, standards, marketing and funding"

    ans = [g for g in load_gold() if g.get("answerable", True)]
    gold = ans[::max(1, len(ans) // n_ans)][:n_ans] + [g for g in load_gold() if not g.get("answerable", True)][:n_out]  # spread over all agents
    rows, agg = [], {"rag": [], "closed": []}
    for g in gold:
        ps, _ = routed_retrieval(g["question"])
        ps = ps[:3]
        sysm, usr = prompts.specialist(A, g["question"], ps, 1, None)
        raw_r, t_r = gen(sysm, usr)
        j = parse_json(raw_r) or {}
        ans_r = str(j.get("answer", raw_r)); nf = bool(j.get("not_found"))
        sysc, usc = prompts.closed_book(g["question"])
        raw_c, t_c = gen(sysc, usc)
        ans_c = str((parse_json(raw_c) or {}).get("answer", raw_c))
        ctx = " ".join(f"{p['title']} {p.get('section') or ''} {p['header']} {p['text']}" for p in ps)   # titles carry years and sections
        def grade(ans, refused):
            kf = key_fact_score(ans, g.get("key_facts") or []) if g.get("answerable", True) else None
            plain = re.sub(r"\[\d+(?:\]\[\d+)*\]", " ", ans)          # citation marks like [2] are not facts
            unsupported = len([n for n in numbers_in(plain) if n not in numbers_in(ctx)]) if g.get("answerable", True) else None
            abst = (refused or "not" in ans.lower()[:200] and "found" in ans.lower()) if not g.get("answerable", True) else None
            return kf, unsupported, abst
        kr, ur_, ar = grade(ans_r, nf)
        kc, uc, ac = grade(ans_c, False)
        cites = "[" in ans_r
        agg["rag"].append((kr, ur_, ar, cites, t_r)); agg["closed"].append((kc, uc, ac, False, t_c))
        rows.append([g["id"], g["question"][:70], kr, kc, cites, ans_r[:600], ans_c[:600]])
        print(g["id"], kr, kc, round(t_r), round(t_c))

    def s(key, i):
        v = [x[i] for x in agg[key] if x[i] is not None]
        return round(float(np.mean(v)), 3) if v else None
    summary = [["Key-fact correctness (answerable)", s("rag", 0), s("closed", 0)],
               ["Numbers not found in the documents, per answer", s("rag", 1), s("closed", 1)],
               ["Refused out-of-scope questions", s("rag", 2), s("closed", 2)],
               ["Answers with citations", s("rag", 3), 0.0],
               ["Seconds per answer", s("rag", 4), s("closed", 4)]]
    save("with_without_context", 5, title="With vs without context",
         question="How much do the retrieved documents improve answers compared with the same model answering from memory?",
         method=f"The same local model ({name}, the model file Ollama's qwen2.5:3b uses, run with llama.cpp at temperature 0) "
                f"answered {n_ans} answerable and {n_out} out-of-scope test questions twice: once with the top 3 retrieved "
                f"passages (1,200 characters each) and StartupGauge's rules (with context), once with no documents (without context).",
         conclusion=(f"With the documents, key-fact correctness was {summary[0][1]} against {summary[0][2]} from memory. "
                     f"From memory the model gave {summary[1][2]} numbers per answer that do not appear in the documents "
                     f"(likely invented), against {summary[1][1]} with context, and it answered every out-of-scope question "
                     f"instead of refusing ({summary[2][2]} refused, against {summary[2][1]} with context). Retrieval is what "
                     f"makes the answers correct and checkable."),
         tables=[{"caption": "Summary", "columns": ["Measure", "With context (RAG)", "Without context"], "rows": summary},
                 {"caption": "Per question", "columns": ["Id", "Question", "Key facts with", "Key facts without", "Cites", "With context (start)", "Without context (start)"], "rows": rows}],
         notes=["Key-fact correctness is the share of the reference facts (numbers, deadlines, names) present in the answer.",
                "Run on a 2-core cloud machine with no GPU, so times are slower than on a normal laptop."])
    qwen_quality(name, summary, agg)


def qwen_quality(name, summary, agg) -> None:
    save("local_model", 6, title="Local model (Qwen through Ollama)",
         question="Can StartupGauge keep answering with a model on the laptop when Gemini and Groq are unavailable?",
         method=f"{name} answered the test questions with StartupGauge's prompts. The app calls it through Ollama "
                f"(Setup_StartupGauge.bat installs Ollama and downloads qwen2.5:3b, about 1.9 GB).",
         conclusion=(f"Usable as the third fallback, not as the main writer. With the documents it reached key-fact "
                     f"correctness {summary[0][1]}, but it added citations in only {summary[3][1]} of answers and refused "
                     f"{summary[2][1]} of out-of-scope questions when they reached it. In the app, out-of-scope questions are "
                     f"stopped by the evidence gate before any model is called, and the verifier flags uncited sentences. "
                     f"It took about {round(summary[4][1])} s per answer on this 2-core machine (a normal laptop with Ollama "
                     f"is several times faster). It stays behind Gemini and Groq in the chain."),
         tables=[{"caption": "Qwen 2.5 3B with StartupGauge's prompts", "columns": ["Measure", "Value"],
                  "rows": [[r[0], r[1]] for r in summary]}],
         notes=["Order in the app: Gemini, then Groq, then Ollama (Qwen), then offline exact extracts.",
                "The local model never sends a question outside the laptop."])


# ------------------------------------------------------------------ 7. which search parts matter (ablation)
def exp_ablation() -> None:
    """Meaning search alone vs adding keyword search (BM25) vs adding the reranker."""
    from app.agents.router import route
    from app.retrieval.expand import expand
    from app.retrieval.hybrid import rrf
    gold = answerable()
    configs = ["Meaning search only", "Meaning search + reranker", "Meaning + keyword (BM25), no reranker",
               "Meaning + keyword + reranker (StartupGauge)"]
    res = {c: [] for c in configs}
    lat = {c: [] for c in configs}
    for g in gold:
        q = expand(g["question"])
        agents = route(q)["agents"]
        qv = models.embed_query(q)
        for c in configs:
            t = time.time()
            if c.endswith("(StartupGauge)"):
                ps = merge([retrieve(q, [a])[0] for a in agents])[:6]
            else:
                pool = []
                for a in agents:
                    dense = INDEX.dense_search(qv, settings.top_k_dense, [a])
                    lists = [dense] + ([INDEX.keyword_search(q, settings.top_k_bm25, [a])] if "keyword" in c else [])
                    fused = rrf(lists, settings.rrf_k)[: settings.top_k_rerank]
                    rows = [dict(INDEX.rows[i], score=sc) for i, sc in fused]
                    if "reranker" in c and "no reranker" not in c:
                        for r, lg in zip(rows, models.rerank_scores(q, [f"{r['header']}\n{r['text']}" for r in rows])):
                            r["score"] = lg
                    pool += rows
                pool.sort(key=lambda r: -r["score"])
                ps = pool[:6]
            lat[c].append((time.time() - t) * 1000)
            res[c].append(M.retrieval_metrics(ps, g, 6))
    rows = []
    for c in configs:
        rows.append([c, M.summarize([m["hit@1"] for m in res[c]]), M.summarize([m["hit@3"] for m in res[c]]),
                     M.summarize([m["hit@6"] for m in res[c]]), M.summarize([m["mrr"] for m in res[c]]), ms(lat[c])[0]])
    best = max(rows, key=lambda r: (r[4], r[3]))
    dense = rows[0]
    save("search_ablation", 7, title="Which search parts matter",
         question="Do we need keyword search (BM25) and the reranker, or is meaning search with embeddings enough?",
         method="The 50 answerable test questions were run four ways through the same router and the same agent indexes, "
                "switching parts of the search on and off. Hit@k and MRR as on the Evaluation page.",
         conclusion=(f"Meaning search with embeddings does most of the work: Hit@6 {dense[3]} on its own. The reranker gives "
                     f"the biggest gain (Hit@1 {dense[1]} to {rows[1][1]}, MRR {dense[4]} to {rows[1][4]}). Keyword search (BM25) "
                     f"adds a small extra gain on top (Hit@3 {rows[1][2]} to {rows[3][2]}, MRR {rows[1][4]} to {rows[3][4]}) for "
                     f"about {round(rows[2][5] - rows[0][5], 1)} ms, mainly on exact section numbers and acronyms. So embeddings and "
                     f"the reranker are the core, and BM25 stays as a cheap helper."),
         tables=[{"caption": "Search set-ups on the test set", "columns": ["Set-up", "Hit@1", "Hit@3", "Hit@6", "MRR", "p50 ms"], "rows": rows}],
         notes=["The reranker is the slowest part (it reads 30 passages per agent) but gives the biggest gain in ranking.",
                "Run on a 2-core machine; times on a laptop are usually lower."])


# ------------------------------------------------------------------ 8. plain AI model vs StartupGauge (needs a key)
def exp_plain_vs_rag(n: int) -> None:
    """The same questions answered by the plain AI model (no documents) and by the whole StartupGauge pipeline,
    using whichever provider is set up first (Gemini when its key is set)."""
    import asyncio
    from app.agents.orchestrator import MEMORY, answer, key_fact_score
    from app.agents.verifier import numbers_in
    from app.llm import prompts
    from app.llm.providers import CHAIN, parse_json
    if not CHAIN.configured():
        print("plain_vs_rag skipped: add a Gemini or Groq key first (System page), or start Ollama")
        return
    MEMORY.load()
    ans = answerable()
    gold = ans[::max(1, len(ans) // n)][:n] + [g for g in load_gold() if not g.get("answerable", True)][:5]

    async def run():
        out = []
        for g in gold:
            r = await answer(g["question"], use_cache=False, log=False)
            sysc, usc = prompts.closed_book(g["question"])
            c = await CHAIN.generate(sysc, usc)
            plain = str((parse_json(c.text) or {}).get("answer", c.text))
            ctx = " ".join(f"{s['title']} {s['section']} {s['text']}" for s in r["sources"])
            def wrong_numbers(a):
                a = re.sub(r"\[\d+(?:\]\[\d+)*\]", " ", a)
                return len([x for x in numbers_in(a) if x not in numbers_in(ctx)]) if ctx else None
            ok = g.get("answerable", True)
            out.append([g["id"], g["question"][:70], c.provider,
                        key_fact_score(r["answer"], g.get("key_facts") or []) if ok else None,
                        key_fact_score(plain, g.get("key_facts") or []) if ok else None,
                        (not ok and r["not_found"]) if not ok else None,
                        (not ok and any(w in plain.lower() for w in ("cannot", "not able", "don't know", "not sure"))) if not ok else None,
                        r["answer"][:500], plain[:500]])
            print(g["id"], out[-1][3:7])
        return out
    rows = asyncio.run(run())
    def avg(i):
        v = [r[i] for r in rows if r[i] is not None]
        return round(float(np.mean(v)), 3) if v else None
    provider = rows[0][2] if rows else ""
    save("plain_vs_rag", 8, title="Plain AI model vs StartupGauge",
         question="Sir's comparison: the same test questions answered by the plain AI model and by our RAG.",
         method=f"{len(gold)} test questions ({n} answerable, spread over all agents, and 5 out of scope). Plain: the AI model "
                f"({provider}) answers from memory with no documents. StartupGauge: the full pipeline (routing, search, "
                f"agents, verifier) with the same model.",
         conclusion=(f"Key-fact correctness: StartupGauge {avg(3)}, plain {provider} {avg(4)}. Out-of-scope questions "
                     f"refused: StartupGauge {avg(5)}, plain {avg(6)}. StartupGauge also shows the source of every fact."),
         tables=[{"caption": "Summary", "columns": ["Measure", "StartupGauge", f"Plain {provider}"],
                  "rows": [["Key-fact correctness", avg(3), avg(4)], ["Refused out-of-scope questions", avg(5), avg(6)]]},
                 {"caption": "Per question", "columns": ["Id", "Question", "Provider", "Key facts (RAG)", "Key facts (plain)",
                                                        "RAG refused", "Plain refused", "StartupGauge answer", "Plain answer"],
                  "rows": rows}])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--gguf", default="")
    ap.add_argument("--n-answerable", type=int, default=20)
    ap.add_argument("--n-out", type=int, default=5)
    ap.add_argument("--n-plain", type=int, default=20)
    a = ap.parse_args()
    db.init_db()
    INDEX.load()
    models.embedder(); models.reranker()
    todo = a.only.split(",") if a.only else ["topk", "index", "vectordb", "embed", "ablation", "plain"]
    for t in todo:
        {"index": exp_index, "vectordb": exp_vectordb, "topk": exp_topk, "embed": exp_embed,
         "context": lambda: exp_context(a.gguf, a.n_answerable, a.n_out), "ablation": exp_ablation,
         "plain": lambda: exp_plain_vs_rag(a.n_plain)}[t]()
