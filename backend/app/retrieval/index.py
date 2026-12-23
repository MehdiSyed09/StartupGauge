"""The searchable corpus: one separate index per specialist agent, plus one over everything.

Why separate indexes per agent
  * each specialist searches only its own documents, so a bigger corpus does not dilute its results
  * a smaller index is faster to search and can be rebuilt on its own when its documents change
  * the router and the "widen the search" fallback use the index over all documents

Vector search backends (setting VECTOR_INDEX, compared in docs/BENCHMARKS.md)
  faiss_flat : exact search with a FAISS IndexFlatIP (default). Checks every vector, so recall is 1.0;
               FAISS does it in optimised C++ code. Falls back to numpy if faiss-cpu is missing.
  flat  : exact search, numpy matrix multiply (same results as faiss_flat).
  ivf   : FAISS IVF-Flat. Splits vectors into clusters (nlist) and searches only the closest
          clusters (nprobe). Faster on big corpora, can miss a few results.
  hnsw  : FAISS HNSW. A layered graph of neighbours; very fast and accurate, uses more memory.
  postgres + pgvector (VECTOR_STORE=postgres) offers the same HNSW and IVF-Flat inside the database.
"""
from __future__ import annotations

import json
import math
import threading
from pathlib import Path

import numpy as np
from sqlalchemy import select, text

from ..config import settings
from ..store import db
from .bm25 import BM25
from .headings import tidy

INDEX_DIR = Path(settings.data_dir) / "index"
CHOICE = Path(settings.data_dir) / "index_choice.txt"        # remembers the admin's index choice across restarts
BACKENDS = {"faiss_flat": "FAISS Flat (exact)", "hnsw": "FAISS HNSW (graph, approximate)",
            "ivf": "FAISS IVF-Flat (clusters, approximate)", "flat": "NumPy exact"}
if CHOICE.exists() and CHOICE.read_text().strip() in BACKENDS:
    settings.vector_index = CHOICE.read_text().strip()


class SubIndex:
    """Vectors + keyword index for one group of passages (one agent, or everything)."""

    def __init__(self, name: str, ids: np.ndarray, vectors: np.ndarray, texts: list[str]):
        self.name = name
        self.ids = ids                                   # global passage numbers (chunks.idx)
        self.vecs = np.ascontiguousarray(vectors, dtype=np.float32)
        self.bm25 = BM25(texts, settings.bm25_k1, settings.bm25_b) if texts else None
        self.ann = None
        self.backend = "flat"
        kind = settings.vector_index
        if kind == "faiss_flat" or (kind in ("ivf", "hnsw") and len(ids) > 200):
            self._build_ann(kind)

    def _build_ann(self, kind: str) -> None:
        try:
            import faiss
        except ImportError:
            print("faiss-cpu not installed: using exact (flat) search")
            return
        d = self.vecs.shape[1]
        if kind == "faiss_flat":
            ann = faiss.IndexFlatIP(d)                       # exact inner product = cosine on unit vectors
        elif kind == "ivf":
            nlist = max(4, int(math.sqrt(len(self.ids))))
            quant = faiss.IndexFlatIP(d)
            ann = faiss.IndexIVFFlat(quant, d, nlist, faiss.METRIC_INNER_PRODUCT)
            ann.train(self.vecs)
            ann.nprobe = min(settings.ivf_nprobe, nlist)
        else:
            ann = faiss.IndexHNSWFlat(d, settings.hnsw_m, faiss.METRIC_INNER_PRODUCT)
            ann.hnsw.efConstruction = settings.hnsw_ef_construction
            ann.hnsw.efSearch = settings.hnsw_ef_search
        ann.add(self.vecs)
        self.ann, self.backend = ann, kind

    def dense(self, qvec: np.ndarray, k: int) -> list[tuple[int, float]]:
        if not len(self.ids):
            return []
        k = min(k, len(self.ids))
        if self.ann is not None:
            sims, pos = self.ann.search(qvec[None, :].astype(np.float32), k)
            return [(int(self.ids[p]), float(s)) for p, s in zip(pos[0], sims[0]) if p >= 0]
        sims = self.vecs @ qvec
        cand = np.argpartition(-sims, k - 1)[:k]
        return sorted(((int(self.ids[i]), float(sims[i])) for i in cand), key=lambda x: (-x[1], x[0]))

    def keyword(self, query: str, k: int) -> list[tuple[int, float]]:
        if not self.bm25:
            return []
        return [(int(self.ids[i]), s) for i, s in self.bm25.search(query, k)]


class CorpusIndex:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.rows: list[dict] = []
        self.vectors: np.ndarray | None = None
        self.version = "empty"
        self.documents: list[dict] = []
        self.agents: dict[str, SubIndex] = {}
        self.all: SubIndex | None = None
        self.centroids: dict[str, np.ndarray] = {}
        self.domain_rows: dict[str, np.ndarray] = {}

    # ------------------------------------------------------------------ load
    def load(self) -> "CorpusIndex":
        with self.lock:
            cols = [c for c in db.chunks.c if c.name != "embedding"]
            with db.engine().connect() as c:
                rows = [dict(r._mapping) for r in c.execute(select(*cols).order_by(db.chunks.c.idx))]
                docs = [dict(r._mapping) for r in c.execute(select(db.documents))]
            titles = {d["doc_id"]: d["title"] for d in docs}
            pages = {d["doc_id"]: d.get("pages") or 99 for d in docs}
            for r in rows:                      # passages carry their document title for citations
                r["title"] = titles.get(r["doc_id"], r["doc_id"])
                r["section"] = tidy(r["title"], r["section"], pages.get(r["doc_id"], 99))
            self.rows, self.documents = rows, docs
            meta_path = INDEX_DIR / "meta.json"
            self.version = json.loads(meta_path.read_text())["version"] if meta_path.exists() else "empty"
            vec_path = INDEX_DIR / "embeddings.npy"
            if not vec_path.exists() or not rows:
                self.vectors, self.agents, self.all = None, {}, None
                return self
            self.vectors = np.load(vec_path, mmap_mode="r")
            if self.vectors.shape[0] != len(rows):
                raise RuntimeError(f"Index mismatch: {self.vectors.shape[0]} vectors vs {len(rows)} passages. "
                                   "Rebuild the knowledge base (python -m scripts.ingest --rebuild).")
            active = [r for r in rows if r.get("active") is not False]          # removed documents are skipped
            dom: dict[str, list[int]] = {}
            for r in active:
                for d in (r.get("domains") or [r["domain"]]):
                    dom.setdefault(d, []).append(r["idx"])
            self.domain_rows = {k: np.array(v, dtype=np.int64) for k, v in dom.items()}
            text_of = lambda i: f"{rows[i]['header']}\n{rows[i]['text']}"  # noqa: E731
            self.agents = {d: SubIndex(d, ids, np.asarray(self.vectors[ids]), [text_of(i) for i in ids])
                           for d, ids in self.domain_rows.items()}
            all_ids = np.array([r["idx"] for r in active], dtype=np.int64)
            self.all = SubIndex("all", all_ids, np.asarray(self.vectors[all_ids]), [text_of(i) for i in all_ids])
            self.centroids = {d: _unit(a.vecs.mean(axis=0)) for d, a in self.agents.items()}
        return self

    # ---------------------------------------------------------------- search
    def _subs(self, domains: list[str] | None) -> list[SubIndex]:
        if not domains:
            return [self.all] if self.all else []
        return [self.agents[d] for d in domains if d in self.agents]

    def dense_search(self, qvec: np.ndarray, k: int, domains: list[str] | None = None) -> list[tuple[int, float]]:
        if settings.vector_store == "postgres":
            try:
                return self._pg_search(qvec, k, domains)
            except Exception as e:  # noqa: BLE001  - database down: fall back to the local copy
                print("pgvector unavailable, using local vectors:", type(e).__name__)
        hits: dict[int, float] = {}
        for s in self._subs(domains):
            for i, sim in s.dense(qvec, k):
                hits[i] = max(sim, hits.get(i, -1.0))
        return sorted(hits.items(), key=lambda x: (-x[1], x[0]))[:k]

    def keyword_search(self, query: str, k: int, domains: list[str] | None = None) -> list[tuple[int, float]]:
        hits: dict[int, float] = {}
        for s in self._subs(domains):
            for i, sc in s.keyword(query, k):
                hits[i] = max(sc, hits.get(i, 0.0))
        return sorted(hits.items(), key=lambda x: (-x[1], x[0]))[:k]

    def _pg_search(self, qvec, k, domains):
        vec = "[" + ",".join(f"{x:.6f}" for x in qvec) + "]"
        where = "WHERE domain = ANY(:domains) AND active IS NOT FALSE" if domains else "WHERE active IS NOT FALSE"
        sql = text(f"SELECT idx, 1 - (embedding <=> CAST(:q AS vector)) AS sim FROM chunks {where} "
                   f"ORDER BY embedding <=> CAST(:q AS vector) LIMIT :k")
        with db.engine().connect() as c:
            c.exec_driver_sql(f"SET hnsw.ef_search = {int(settings.hnsw_ef_search)}")
            c.exec_driver_sql("SET hnsw.iterative_scan = relaxed_order")   # keeps results when filtering
            params = {"q": vec, "k": k}
            if domains:
                params["domains"] = list(domains)
            return [(int(r.idx), float(r.sim)) for r in c.execute(sql, params)]

    def set_backend(self, kind: str) -> dict:
        """Switch the vector index (faiss_flat, hnsw, ivf or flat) and rebuild every agent index."""
        if kind not in BACKENDS:
            raise ValueError(f"Unknown index type: {kind}")
        with self.lock:
            settings.vector_index = kind
            CHOICE.parent.mkdir(parents=True, exist_ok=True)
            CHOICE.write_text(kind)
            self.load()
        return self.stats()

    def stats(self) -> dict:
        return {"documents": len([d for d in self.documents if d.get("status", "active") != "removed"]),
                "chunks": int(len(self.all.ids)) if self.all else 0,
                "by_domain": {d: int(len(a.ids)) for d, a in self.agents.items()},
                "version": self.version, "vector_store": settings.vector_store,
                "vector_index": self.all.backend if self.all else settings.vector_index,
                "separate_agent_indexes": len(self.agents)}


def _unit(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v)
    return v / n if n else v


INDEX = CorpusIndex()
