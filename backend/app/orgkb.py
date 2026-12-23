"""Each organization's own knowledge base (Module 3).

The flow Sir described: the super admin creates an organization and its admin; the admin adds the
organization's documents and then the team; everyone in the team searches those documents by default.

  upload (Files page)  ->  stored  ->  processing  ->  ready  (or failed, with the reason)
      read the text (PDF, Word, text)  ->  prompt-injection check  ->  same chunker as the shared
      knowledge base  ->  same embedding model  ->  org_chunks rows tagged with the workspace_id

Segregation: every read filters by workspace_id, and the search is given the workspace of the person
asking, never one from the request. Organization A's passages cannot reach organization B's answers,
the answer cache or the router. Removing a file removes its passages at once.

The shared (global) knowledge base is not touched: its index, evaluation and benchmarks stay as they are.
"""
from __future__ import annotations

import html
import re
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from sqlalchemy import delete, func, insert, select, update

from .config import settings
from .store import db

ORG = "org"                       # the "domain" of organization passages
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="orgkb")   # one file at a time
_lock = threading.Lock()
_changes: dict[str, int] = {}        # how often an organization's files changed: see _load
MOST_WORD_TEXT = 60 * 1024 * 1024
_cache: dict[str, tuple[np.ndarray, list[dict]]] = {}
PROGRESS = {"running": False, "queued": 0, "done": 0, "failed": 0, "started_at": None, "finished_at": None}


# ------------------------------------------------------------------ reading files
def _docx_pages(data: bytes) -> list[dict]:
    """Word text without extra libraries: paragraphs from word/document.xml; a page break starts a new page."""
    import io
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if z.getinfo("word/document.xml").file_size > MOST_WORD_TEXT:      # a small file can unpack to gigabytes
            raise ValueError("This Word file is too large when opened. Split it into smaller files.")
        xml = z.read("word/document.xml").decode("utf-8", errors="ignore")
    pages, cur = [], []
    for para in re.split(r"</w:p>", xml):
        if re.search(r'<w:br [^>]*w:type="page"', para) and cur:
            pages.append("\n".join(cur))
            cur = []
        para = re.sub(r"<w:tab/>", " ", para)
        text = "".join(html.unescape(t) for t in re.findall(r"<w:t(?:\s[^>]*)?>([^<]*)</w:t>", para)).strip()
        if text:
            cur.append(text)
    if cur:
        pages.append("\n".join(cur))
    return [{"page": i, "text": t} for i, t in enumerate(pages, start=1)]


def _txt(data: bytes) -> str:
    for enc in ("utf-8", "utf-16", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def _pdf_pages(data: bytes) -> list[dict]:
    """Like the shared loader, but a short page is kept: the shared one drops pages under 15 words
    (tables of contents, cover pages of long laws), which would lose a one-paragraph internal memo."""
    import io
    import re as _re
    from pypdf import PdfReader
    from .ingest.loaders import _repeated_lines
    raw = []
    for p in PdfReader(io.BytesIO(data)).pages:
        try:
            raw.append(p.extract_text() or "")
        except Exception:  # noqa: BLE001  - one bad page must not lose the others
            raw.append("")
    rep = _repeated_lines(raw) if len(raw) >= 3 else set()
    pages = []
    for i, t in enumerate(raw, start=1):
        if rep:
            t = "\n".join(l for l in t.splitlines() if _re.sub(r"\d+", "#", l.strip()) not in rep)
        pages.append({"page": i, "text": t})
    return pages


def extract_pages(path: Path, kind: str) -> list[dict]:
    from .ingest.loaders import clean_text
    data = path.read_bytes()
    if kind == "pdf":
        pages = _pdf_pages(data)
    elif kind == "docx":
        pages = _docx_pages(data)
    else:
        pages = [{"page": 1, "text": _txt(data)}]
    out = []
    for p in pages:
        t = clean_text(p["text"])
        if t.strip():
            out.append({"page": p["page"], "text": t})
    return out


# ------------------------------------------------------------------ indexing
def _windows(doc: dict, pages: list[dict], size: int = 180, overlap: int = 30) -> list[dict]:
    """Plain word windows over every page: nothing is left out, however short the note."""
    out = []
    for p in pages:
        w = p["text"].split()
        for start in range(0, max(1, len(w)), size - overlap):
            part = w[start:start + size]
            if part:
                out.append({"section": "", "page_start": p["page"], "page_end": p["page"], "text": " ".join(part)})
            if start + size >= len(w):
                break
    from .ingest.chunker import _finish
    return _finish(doc, out)


def make_chunks(doc: dict, pages: list[dict]) -> list[dict]:
    """The shared chunker (semantic by default). It skips passages under 25 words, which suits long laws
    but would lose a short internal note, so if it covers less than 90% of the words the file is cut into
    plain overlapping windows instead."""
    from .ingest.chunker import chunk_document
    total = sum(len(p["text"].split()) for p in pages)
    chunks = chunk_document(doc, pages)
    covered = sum(len(c["text"].split()) for c in chunks)
    if not chunks or covered < 0.9 * total:
        chunks = _windows(doc, pages)
    return chunks


def _friendly(e: Exception, kind: str) -> str:
    if isinstance(e, ValueError) and not type(e).__module__.startswith("pypdf"):
        return str(e)
    if kind == "pdf":
        return "This PDF could not be opened. It may be damaged or protected with a password. Save it again as PDF and upload it."
    if kind == "docx":
        return "This Word file could not be opened. It may be damaged. Save it again as .docx and upload it."
    return f"The file could not be read ({type(e).__name__})."


def _set(fid: str, **values) -> None:
    with db.engine().begin() as c:
        c.execute(update(db.uploaded_file).where(db.uploaded_file.c.id == fid).values(**values))


def index_file(fid: str) -> dict:
    """Reads, checks, chunks and embeds one uploaded file into its organization's knowledge base."""
    from .retrieval import models
    from .security import injection_signals
    with db.engine().connect() as c:
        r = c.execute(select(db.uploaded_file).where(db.uploaded_file.c.id == fid)).first()
    if not r:
        return {"status": "gone"}
    _set(fid, status="processing", error=None)
    try:
        path = Path(settings.private_media_dir) / r.stored_path
        if not path.is_file():
            raise ValueError("The file is missing on the server. Delete it and upload it again.")
        pages = extract_pages(path, r.file_type)
        words = sum(len(p["text"].split()) for p in pages)
        if words < 5:
            raise ValueError("No readable text found. A scanned PDF needs OCR (text recognition) before it can be searched.")
        signals = injection_signals(" ".join(p["text"] for p in pages))
        doc = {"id": f"org-{fid}", "title": r.original_name, "domain": ORG, "domains": [ORG]}
        chunks = make_chunks(doc, pages)
        if not chunks:
            raise ValueError("No passages could be made from this file.")
        vecs = models.embed_passages([f"{c['header']}\n{c['text']}" for c in chunks]).astype(np.float32)
        rows = [{"workspace_id": r.workspace_id, "file_id": fid, "chunk_no": i, "title": c["title"],
                 "section": c["section"], "page_start": c["page_start"], "page_end": c["page_end"],
                 "header": c["header"], "text": c["text"], "embedding": v.tobytes()}
                for i, (c, v) in enumerate(zip(chunks, vecs))]
        with db.engine().begin() as c:
            still = c.execute(select(db.uploaded_file.c.id).where(db.uploaded_file.c.id == fid)).first()
            c.execute(delete(db.org_chunks).where(db.org_chunks.c.file_id == fid))
            if not still:                      # deleted while it was being read: keep nothing
                return {"status": "gone"}
            c.execute(insert(db.org_chunks), rows)
            c.execute(update(db.uploaded_file).where(db.uploaded_file.c.id == fid).values(
                status="ready", n_passages=len(rows), error=None, indexed_at=db.now(),
                flags=("instruction-like text found: " + ", ".join(signals)) if signals else None))
        invalidate(r.workspace_id)
        db.audit("file_indexed", f"{len(rows)} passages", None, "file", fid, r.workspace_id)
        return {"status": "ready", "passages": len(rows)}
    except Exception as e:  # noqa: BLE001  - a bad file must never stop the others
        msg = _friendly(e, r.file_type)
        with db.engine().begin() as c:
            c.execute(delete(db.org_chunks).where(db.org_chunks.c.file_id == fid))
        _set(fid, status="failed", error=msg[:300], n_passages=0, indexed_at=db.now())
        invalidate(r.workspace_id)
        return {"status": "failed", "error": msg}


def _run(fid: str) -> None:
    res = index_file(fid)
    if PROGRESS["running"]:
        PROGRESS["done"] += 1
        PROGRESS["failed"] += res.get("status") == "failed"
        if PROGRESS["done"] >= PROGRESS["queued"]:
            PROGRESS.update(running=False, finished_at=db.now())


def enqueue(fid: str) -> None:
    if settings.org_knowledge_base:
        _pool.submit(_run, fid)


def process_pending() -> int:
    """At start-up: files saved before indexing existed, or interrupted mid-way, are indexed now."""
    if not settings.org_knowledge_base:
        return 0
    with db.engine().connect() as c:
        ids = [r.id for r in c.execute(select(db.uploaded_file.c.id).where(
            db.uploaded_file.c.status.in_(("stored", "processing"))))]
    for fid in ids:
        enqueue(fid)
    return len(ids)


def reindex_all(workspace_id: str | None = None) -> int:
    """Super admin roll-out: every organization's files go through the CURRENT reader, chunker and
    embedding model again (after an update), so all organizations get the change at once."""
    with db.engine().connect() as c:
        stmt = select(db.uploaded_file.c.id)
        if workspace_id:
            stmt = stmt.where(db.uploaded_file.c.workspace_id == workspace_id)
        ids = [r.id for r in c.execute(stmt)]
    PROGRESS.update(running=bool(ids), queued=len(ids), done=0, failed=0, started_at=db.now(),
                    finished_at=None if ids else db.now())
    for fid in ids:
        _pool.submit(_run, fid)
    return len(ids)


def remove_file(fid: str, workspace_id: str) -> None:
    with db.engine().begin() as c:
        c.execute(delete(db.org_chunks).where(db.org_chunks.c.file_id == fid,
                                              db.org_chunks.c.workspace_id == workspace_id))
    invalidate(workspace_id)


def remove_workspace(workspace_id: str) -> None:
    with db.engine().begin() as c:
        c.execute(delete(db.org_chunks).where(db.org_chunks.c.workspace_id == workspace_id))
    invalidate(workspace_id)


def status_summary() -> dict:
    with db.engine().connect() as c:
        by_status = {r.status: r.n for r in c.execute(select(db.uploaded_file.c.status, func.count().label("n"))
                                                       .group_by(db.uploaded_file.c.status))}
        passages = c.execute(select(func.count()).select_from(db.org_chunks)).scalar() or 0
        orgs = c.execute(select(func.count(func.distinct(db.org_chunks.c.workspace_id)))).scalar() or 0
    return {"files_by_status": {s: by_status.get(s, 0) for s in ("stored", "processing", "ready", "failed")},
            "passages": passages, "organizations_with_documents": orgs, "reindex": dict(PROGRESS)}


# ------------------------------------------------------------------ search (always inside one workspace)
def invalidate(workspace_id: str | None) -> None:
    with _lock:
        _cache.pop(workspace_id, None)
        _changes[workspace_id] = _changes.get(workspace_id, 0) + 1


def _load(workspace_id: str | None) -> tuple[np.ndarray, list[dict]]:
    if not workspace_id or not settings.org_knowledge_base:
        return np.zeros((0, 384), dtype=np.float32), []
    with _lock:
        hit = _cache.get(workspace_id)
        seen = _changes.get(workspace_id, 0)
    if hit is not None:
        return hit
    with db.engine().connect() as c:
        rs = c.execute(select(db.org_chunks).where(db.org_chunks.c.workspace_id == workspace_id)
                       .order_by(db.org_chunks.c.id)).all()
    rows = [{k: getattr(r, k) for k in ("id", "file_id", "chunk_no", "title", "section", "page_start",
                                        "page_end", "header", "text")} for r in rs]
    m = (np.vstack([np.frombuffer(r.embedding, dtype=np.float32) for r in rs]) if rs
         else np.zeros((0, 384), dtype=np.float32))
    with _lock:
        if _changes.get(workspace_id, 0) == seen:      # a file deleted while we were reading must not come back through the cache
            _cache[workspace_id] = (m, rows)
    return m, rows


def has_documents(workspace_id: str | None) -> bool:
    return bool(_load(workspace_id)[1])


def similarity(workspace_id: str | None, qvec: np.ndarray) -> float:
    """Closest passage in this organization's documents (same scale as the shared knowledge base)."""
    m, rows = _load(workspace_id)
    return float((m @ qvec).max()) if rows else 0.0


def mentions(workspace_id: str | None, word: str) -> bool:
    w = word.lower()
    return any(w in r["text"].lower() or w in (r["title"] or "").lower() for r in _load(workspace_id)[1])


def search(workspace_id: str | None, query: str, rerank_query: str | None = None,
           dense_only: bool = False, k_final: int | None = None) -> tuple[list[dict], dict]:
    """Same steps as the shared search (meaning search, cross-encoder rerank, at most 3 passages per
    document), over this organization's passages only. Passages come back in the shared format."""
    import time
    from .retrieval import models
    m, rows = _load(workspace_id)
    if not rows:
        return [], {"candidates": 0}
    t0 = time.time()
    qv = models.embed_query(query)
    sims = m @ qv
    order = [int(i) for i in np.argsort(-sims)[: settings.org_top_k_dense]]
    cand = [rows[i] for i in order]
    t1 = time.time()
    if dense_only:
        logits = [(float(sims[i]) - settings.urdu_dense_floor) * 40 for i in order]
    else:
        logits = models.rerank_scores(rerank_query or query, [f"{r['header']}\n{r['text']}" for r in cand])
    out = []
    for rank, (i, r, lg) in enumerate(zip(order, cand, logits), start=1):
        out.append({"idx": 1_000_000_000 + r["id"], "chunk_id": f"org-{r['file_id']}:{r['chunk_no']:05d}",
                    "doc_id": f"org-{r['file_id']}", "file_id": r["file_id"], "title": r["title"], "domain": ORG,
                    "section": r["section"], "page_start": r["page_start"], "page_end": r["page_end"],
                    "text": r["text"], "header": r["header"], "rerank": round(float(lg), 3), "rrf": 0.0,
                    "dense_rank": rank, "bm25_rank": None, "dense_sim": round(float(sims[i]), 4)})
    out.sort(key=lambda c: (-c["rerank"], c["idx"]))
    picked, per_doc = [], {}
    for c in out:
        if per_doc.get(c["doc_id"], 0) >= settings.max_chunks_per_doc:
            continue
        per_doc[c["doc_id"]] = per_doc.get(c["doc_id"], 0) + 1
        picked.append(c)
        if len(picked) >= (k_final or settings.top_k_final):
            break
    return picked, {"search_ms": int((t1 - t0) * 1000), "rerank_ms": int((time.time() - t1) * 1000),
                    "candidates": len(cand)}
