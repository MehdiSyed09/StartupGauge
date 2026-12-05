"""Checks the vector index types: FAISS Flat (default), FAISS HNSW, IVF and NumPy exact.
Each backend is built for every agent index and must find the same top passages as exact search."""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.retrieval import models  # noqa: E402
from app.retrieval.index import INDEX, CHOICE  # noqa: E402
from app.evaluation.runner import load_gold  # noqa: E402

fails = 0
def check(name, ok):
    global fails
    print(("PASS " if ok else "FAIL ") + name); fails += 0 if ok else 1

before = CHOICE.read_text() if CHOICE.exists() else None
INDEX.load()
qs = [g["question"] for g in load_gold() if g.get("answerable", True)][:20]
vecs = [models.embed_query(q) for q in qs]
INDEX.set_backend("flat")
exact = [[i for i, _ in INDEX.dense_search(v, 10)] for v in vecs]
for kind, need in (("faiss_flat", 1.0), ("hnsw", 0.9), ("ivf", 0.7)):
    st = INDEX.set_backend(kind)
    check(f"{kind}: every agent index built with {kind}", all(a.backend == kind for a in INDEX.agents.values()) and st["vector_index"] == kind)
    got = [[i for i, _ in INDEX.dense_search(v, 10)] for v in vecs]
    rec = sum(len(set(a) & set(b)) for a, b in zip(got, exact)) / (10 * len(qs))
    check(f"{kind}: recall@10 against exact search {rec:.2f} >= {need}", rec >= need)
check("choice is remembered on disk", CHOICE.read_text().strip() == "ivf")
INDEX.set_backend(before.strip() if before else "faiss_flat")
check("restored the starting index type", INDEX.stats()["vector_index"] == (before.strip() if before else "faiss_flat"))
print(f"\n{fails} failed")
sys.exit(1 if fails else 0)
