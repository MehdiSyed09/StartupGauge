"""The library: which agents and documents exist, reading a source at its page, and the super admin's changes to it."""
from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select

from .. import security as sec
from ..agents import orchestrator
from ..agents.registry import AGENTS, ORG_AGENT
from ..auth import current_user, require_admin, require_user
from ..background import run_later
from ..config import settings
from ..evaluation import dataset
from ..ingest import pipeline
from ..module1 import workspaces
from ..retrieval.index import INDEX
from ..store import db

router = APIRouter()


@router.get("/api/agents")
async def agents(user: dict | None = Depends(current_user)):
    stats = INDEX.stats()["by_domain"]
    out = [{"key": a.key, "name": a.name, "covers": a.covers, "examples": list(a.examples),
            "passages": stats.get(a.key, 0),
            "documents": sum(1 for d in INDEX.documents if a.key in (d.get("domains") or [d["domain"]])
                             and d.get("status", "active") != "removed")}
           for a in AGENTS.values()]
    ws = workspaces.current_workspace(user) if user else None
    if ws:                                        # the seventh agent: this organization's own files, if it has any
        with db.engine().connect() as c:
            files = c.execute(select(func.count(), func.coalesce(func.sum(db.uploaded_file.c.n_passages), 0))
                              .where(db.uploaded_file.c.workspace_id == ws["id"],
                                     db.uploaded_file.c.status == "ready")).first()
        if files and files[0]:
            out.insert(0, {"key": ORG_AGENT.key, "name": ORG_AGENT.name, "covers": ORG_AGENT.covers, "examples": [],
                           "passages": int(files[1] or 0), "documents": int(files[0])})
    return out


@router.get("/api/documents")
async def documents(user: dict | None = Depends(require_user)):
    """Everyone can see which documents answers come from; only admins can change them."""
    keep = ("doc_id", "title", "domain", "url", "pages", "n_chunks", "added_at", "version", "status", "flags")
    return sorted(({k: d.get(k) for k in keep} for d in INDEX.documents if d.get("status", "active") != "removed"),
                  key=lambda d: (d["domain"], d["title"]))


@router.get("/api/documents/{doc_id}/file")
async def document_file(doc_id: str, _user=Depends(require_user)):
    """The original document, opened in the browser. The link on a source adds #page=27, so it opens at the cited page."""
    d = next((d for d in INDEX.documents if d["doc_id"] == doc_id and d.get("status", "active") != "removed"), None)
    folder = (Path(settings.corpus_dir) / "raw").resolve()
    path = (folder / (d.get("file") or "")).resolve() if d else None
    if not path or path.parent != folder or not path.is_file():
        raise HTTPException(404, "This document is not in the library.")
    kind = {".pdf": "application/pdf"}.get(path.suffix.lower(), "text/plain; charset=utf-8")
    return FileResponse(path, media_type=kind, filename=path.name, content_disposition_type="inline")


@router.get("/api/documents/{doc_id}/versions")
async def document_versions(doc_id: str, _admin=Depends(require_admin)):
    with db.engine().connect() as c:
        rs = c.execute(select(db.document_versions).where(db.document_versions.c.doc_id == doc_id)
                       .order_by(db.document_versions.c.version.desc())).all()
    return [dict(r._mapping) for r in rs]


def _check_upload(file: UploadFile, data: bytes) -> str:
    ext = Path(file.filename or "").suffix.lower()
    if ext not in (".pdf", ".txt"):
        raise HTTPException(400, "Only PDF or TXT files can be added.")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(400, f"The file is larger than {settings.max_upload_mb} MB.")
    if ext == ".pdf" and not data.startswith(b"%PDF"):
        raise HTTPException(400, "This file is not a real PDF.")
    return ext


@router.post("/api/documents")
async def upload(file: UploadFile = File(...), title: str = Form(..., max_length=200), domain: str = Form(...),
                 note: str = Form("", max_length=300), replace_id: str = Form("", max_length=120),
                 admin=Depends(require_admin)):
    """New file name = new document. Same name, or replace_id set = a new version of that document."""
    if domain not in AGENTS:
        raise HTTPException(400, f"Pick one of: {', '.join(AGENTS)}")
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    ext = _check_upload(file, data)
    try:
        info = await asyncio.to_thread(pipeline.add_or_replace, data, ext, sec.clean_text(title, "the title", 200, True),
                                       domain, admin["email"], note, replace_id or Path(file.filename or "document").stem)
    except ValueError as e:
        raise HTTPException(400, str(e))
    await asyncio.to_thread(orchestrator.MEMORY.load)       # corpus changed -> old cached answers retire
    db.audit("document_" + info["action"], f"{info['doc_id']} v{info['version']}", admin["id"])
    run_later(dataset.synthesize_for_least_covered(n_docs=1, per_doc=3), "test questions for the new document")
    return info


@router.delete("/api/documents/{doc_id}")
async def remove_document(doc_id: str, admin=Depends(require_admin)):
    info = await asyncio.to_thread(pipeline.remove_document, doc_id, admin["email"])
    await asyncio.to_thread(orchestrator.MEMORY.load)
    db.audit("document_removed", doc_id, admin["id"])
    return info
