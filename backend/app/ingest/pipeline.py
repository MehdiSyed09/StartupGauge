"""Step 3 of RAG - EMBED + STORE: build the knowledge base from corpus/manifest.json.

    python -m scripts.ingest --rebuild      # full rebuild (about 5-10 minutes on a laptop CPU)
    POST /api/documents (upload in the UI)  # add one document without rebuilding
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import numpy as np
from sqlalchemy import delete, func, insert, select, update

from ..config import settings
from ..retrieval import models
from ..retrieval.index import INDEX, INDEX_DIR
from ..store import db
from .chunker import chunk_document
from .loaders import load_file

CORPUS = Path(settings.corpus_dir)


def _doc_path(d: dict) -> Path:
    raw = CORPUS / "raw"
    for ext in (".pdf", ".txt", ".html"):
        p = raw / f"{d['id']}{ext}"
        if p.exists():
            return p
    raise FileNotFoundError(d["id"])


def file_hash(path: Path) -> str:
    """SHA-256 of the file: shows whether a re-uploaded document really changed."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _version(manifest: list[dict]) -> str:
    key = json.dumps([sorted(d["id"] for d in manifest), settings.chunk_words, settings.chunk_overlap_words,
                      settings.embed_model] + ([settings.chunking, settings.semantic_min_words, settings.semantic_max_words,
                      settings.semantic_breakpoint_percentile] if settings.chunking != "fixed" else []))
    return hashlib.sha1(key.encode()).hexdigest()[:10]


def _embed_rows(rows: list[dict], log) -> np.ndarray:
    """Embeds in batches and saves a checkpoint after each one, so an interrupted build
    (laptop asleep, window closed) resumes where it stopped."""
    texts = [f"{r['header']}\n{r['text']}" for r in rows]
    key = hashlib.sha1(("\x00".join(texts) + settings.embed_model).encode()).hexdigest()[:16]
    ck = INDEX_DIR / f"checkpoint_{key}.npy"
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    done = np.load(ck) if ck.exists() else np.zeros((0, 384), dtype=np.float32)
    if len(done):
        log(f"  resuming from checkpoint: {len(done)}/{len(texts)} passages already embedded")
    t0 = time.time()
    for i in range(len(done), len(texts), 128):
        done = np.vstack([done, models.embed_passages(texts[i:i + 128])])
        np.save(ck, done)
        log(f"  embedded {len(done)}/{len(texts)} passages ({time.time() - t0:.0f}s)")
    ck.unlink(missing_ok=True)
    return done.astype(np.float32) if len(done) else np.zeros((0, 384), dtype=np.float32)


def build(rebuild: bool = True, log=print) -> dict:
    db.init_db()
    manifest = [m for m in json.loads((CORPUS / "manifest.json").read_text(encoding="utf-8")) if not m.get("removed")]
    all_rows, doc_rows = [], []
    for d in manifest:
        t = time.time()
        pages = load_file(_doc_path(d))
        ch = chunk_document(d, pages)
        for c in ch:
            c["idx"] = len(all_rows)
            all_rows.append(c)
        doc_rows.append({"doc_id": d["id"], "title": d["title"], "domain": d["domain"],
                         "domains": d.get("domains", [d["domain"]]), "url": d.get("url"),
                         "file": _doc_path(d).name, "pages": len(pages), "n_chunks": len(ch), "added_at": db.now(),
                         "version": int(d.get("version", 1)), "content_hash": file_hash(_doc_path(d)),
                         "added_by": d.get("added_by", "system")})
        log(f"{d['id']}: {len(pages)} pages -> {len(ch)} chunks ({time.time() - t:.1f}s)")
    log(f"Embedding {len(all_rows)} passages with {settings.embed_model} ...")
    vecs = _embed_rows(all_rows, log)
    _write(doc_rows, all_rows, vecs, _version(manifest), replace=True)
    with db.engine().begin() as c:               # version history: one active record per document
        c.execute(delete(db.document_versions))
        c.execute(insert(db.document_versions), [
            {"doc_id": r["doc_id"], "version": r["version"], "title": r["title"], "file": r["file"],
             "content_hash": r["content_hash"], "pages": r["pages"], "n_chunks": r["n_chunks"], "status": "active",
             "added_at": r["added_at"], "added_by": r["added_by"], "note": "initial knowledge base"} for r in doc_rows])
    INDEX.load()
    return INDEX.stats()


def _write(doc_rows, rows, vecs, version, replace: bool) -> None:
    eng = db.engine()
    keys = {c.name for c in db.chunks.c}
    with eng.begin() as c:
        if replace:
            c.execute(delete(db.chunks))
            c.execute(delete(db.documents))
        if doc_rows:
            c.execute(insert(db.documents), doc_rows)
        recs = []
        for r, v in zip(rows, vecs):
            rec = {k: r[k] for k in keys if k in r}
            if db.IS_PG:
                rec["embedding"] = v.tolist()
            recs.append(rec)
        for i in range(0, len(recs), 500):
            c.execute(insert(db.chunks), recs[i:i + 500])
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    path = INDEX_DIR / "embeddings.npy"
    if replace or not path.exists():
        np.save(path, vecs.astype(np.float32))
    else:
        old = np.load(path)
        np.save(path, np.vstack([old, vecs]).astype(np.float32))
    (INDEX_DIR / "meta.json").write_text(json.dumps({"version": version, "embed_model": settings.embed_model,
                                                     "built_at": db.now()}))


def _safe_id(stem: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in stem.lower()).strip("_")[:60] or "document"


def add_or_replace(data: bytes, ext: str, title: str, domain: str, added_by: str, note: str, stem: str,
                   log=lambda *_: None) -> dict:
    """Admin upload. A new name adds a document; the same name adds a NEW VERSION of it.

    Versioning: the old version's passages are switched off (not deleted), its file is kept in
    corpus/archive/, and document_versions records who changed what and when. Nothing is lost.
    """
    from ..security import injection_signals
    doc_id = _safe_id(stem)
    raw, archive = CORPUS / "raw", CORPUS / "archive"
    raw.mkdir(parents=True, exist_ok=True)
    archive.mkdir(parents=True, exist_ok=True)
    tmp = raw / f".upload_{doc_id}{ext}"
    tmp.write_bytes(data)
    try:
        new_hash = file_hash(tmp)
        pages = load_file(tmp)
        if not pages:
            raise ValueError("No readable text found. Scanned PDFs need OCR before they can be added.")
        signals = injection_signals(" ".join(p["text"] for p in pages))
        with db.engine().connect() as c:
            cur = c.execute(select(db.documents).where(db.documents.c.doc_id == doc_id)).first()
            start = c.execute(select(func.coalesce(func.max(db.chunks.c.idx), -1))).scalar() + 1
        if cur and cur.status != "removed" and cur.content_hash == new_hash:
            raise ValueError("This file is exactly the same as the current version, so nothing changed.")
        version = (cur.version or 1) + 1 if cur else 1
        d = {"id": doc_id, "title": title, "domain": domain}
        ch = chunk_document(d, pages)
        for i, c_ in enumerate(ch):
            c_["idx"] = start + i
        vecs = _embed_rows(ch, log)
        with INDEX.lock:
            if cur and cur.file and (raw / cur.file).exists():
                (raw / cur.file).rename(archive / f"{doc_id}_v{cur.version or 1}{Path(cur.file).suffix}")
            final = raw / f"{doc_id}{ext}"
            tmp.rename(final)
            with db.engine().begin() as c:
                if cur:
                    c.execute(update(db.chunks).where(db.chunks.c.doc_id == doc_id).values(active=False))
                    c.execute(update(db.document_versions).where(db.document_versions.c.doc_id == doc_id)
                              .where(db.document_versions.c.status == "active").values(status="superseded"))
                    c.execute(delete(db.documents).where(db.documents.c.doc_id == doc_id))
            doc_row = {"doc_id": doc_id, "title": title, "domain": domain, "domains": [domain], "url": None,
                       "file": final.name, "pages": len(pages), "n_chunks": len(ch), "added_at": db.now(),
                       "version": version, "content_hash": new_hash, "added_by": added_by, "status": "active",
                       "flags": ("instruction-like text found: " + ", ".join(signals)) if signals else None}
            for c_ in ch:
                c_["active"] = True
            new_version = hashlib.sha1(f"{INDEX.version}+{doc_id}+v{version}".encode()).hexdigest()[:10]
            _write([doc_row], ch, vecs, new_version, replace=False)
            with db.engine().begin() as c:
                c.execute(insert(db.document_versions).values(
                    doc_id=doc_id, version=version, title=title, file=final.name, content_hash=new_hash,
                    pages=len(pages), n_chunks=len(ch), status="active", added_at=db.now(), added_by=added_by,
                    note=note or ("first upload" if version == 1 else "new version")))
            manifest_path = CORPUS / "manifest.json"
            manifest = [m for m in json.loads(manifest_path.read_text(encoding="utf-8")) if m["id"] != doc_id]
            manifest.append({"id": doc_id, "title": title, "domain": domain, "url": None, "uploaded": True,
                             "version": version, "added_by": added_by})
            manifest_path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
            INDEX.load()
        return {"doc_id": doc_id, "version": version, "pages": len(pages), "chunks": len(ch),
                "action": "replaced" if cur else "added", "warning": doc_row["flags"]}
    finally:
        tmp.unlink(missing_ok=True)


def remove_document(doc_id: str, removed_by: str) -> dict:
    """Takes a document out of search. Its file and passages are kept for the record."""
    with INDEX.lock:
        with db.engine().begin() as c:
            cur = c.execute(select(db.documents).where(db.documents.c.doc_id == doc_id)).first()
            if not cur or cur.status == "removed":
                raise ValueError("No such document.")
            c.execute(update(db.chunks).where(db.chunks.c.doc_id == doc_id).values(active=False))
            c.execute(update(db.documents).where(db.documents.c.doc_id == doc_id).values(status="removed"))
            c.execute(update(db.document_versions).where(db.document_versions.c.doc_id == doc_id)
                      .where(db.document_versions.c.status == "active")
                      .values(status="removed", note=f"removed by {removed_by}"))
        manifest_path = CORPUS / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for m in manifest:
            if m["id"] == doc_id:
                m["removed"] = True
        manifest_path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
        meta = INDEX_DIR / "meta.json"
        info = json.loads(meta.read_text()) if meta.exists() else {}
        info["version"] = hashlib.sha1(f"{INDEX.version}-{doc_id}".encode()).hexdigest()[:10]
        meta.write_text(json.dumps(info))
        INDEX.load()
    return {"doc_id": doc_id, "removed": True}
