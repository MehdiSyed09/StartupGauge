"""Private uploads per workspace (Module 1, step 9).

Checks before saving: the plan's number and size limits, the REAL file type read from the content with
the `filetype` library (a renamed .exe is refused), and the file name through the content filter.
Files are stored as private_media/<workspace_id>/<random name>, outside every public folder; the
original name lives only in the database. Downloads load the record together with the current
workspace, so another workspace gets "Not found" even with the exact link.

Module 3 (orgkb.py): a saved file gets status "stored" and is queued at once; the indexer reads it, chunks it
for this workspace only and sets "ready" (searchable by the whole team) or "failed" with the reason.
Because a file changes every teammate's answers, the workspace admin can let only admins add documents.
"""
from __future__ import annotations

import secrets
import uuid
from pathlib import Path

import filetype
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import delete, insert, select

from .. import orgkb
from ..auth import current_user
from ..config import settings
from ..store import db
from . import plans as P
from .moderation import require_clean
from .workspaces import NOT_FOUND, need_member

router = APIRouter(prefix="/api", tags=["uploads"])
ALLOWED = {"pdf": "application/pdf",
           "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
           "txt": "text/plain"}


def real_type(data: bytes, name: str) -> str | None:
    """pdf, docx or txt from the bytes themselves; None for anything else."""
    kind = filetype.guess(data[:8192])
    if kind is not None:
        if kind.extension == "pdf":
            return "pdf"
        if kind.extension == "docx" or (kind.extension == "zip" and b"word/" in data[:65536]):
            return "docx"
        return None                                   # exe, images, zip, ... (whatever the name says)
    if name.lower().endswith(".txt") and b"\x00" not in data[:65536]:
        for enc in ("utf-8", "utf-16", "cp1252"):
            try:
                data[:65536].decode(enc)
                return "txt"
            except UnicodeDecodeError:
                continue
    return None


def _root(ws_id: str) -> Path:
    return Path(settings.private_media_dir) / ws_id


@router.get("/workspace/files")
async def list_files(user: dict | None = Depends(current_user)):
    ws = need_member(user)
    with db.engine().connect() as c:
        rows = c.execute(select(db.uploaded_file, db.users.c.name.label("by_name"))
                         .join(db.users, db.users.c.id == db.uploaded_file.c.uploaded_by, isouter=True)
                         .where(db.uploaded_file.c.workspace_id == ws["id"])
                         .order_by(db.uploaded_file.c.created_at.desc())).all()
    can_all = ws["my_role"] in ("admin", "super")
    files = [{"id": r.id, "name": r.original_name, "type": r.file_type, "size_bytes": r.size_bytes,
              "uploaded_by": r.by_name or "Former member", "created_at": r.created_at, "status": r.status,
              "passages": r.n_passages, "error": r.error, "warning": r.flags,
              "can_delete": can_all or r.uploaded_by == user["id"]} for r in rows]
    return {"files": files, "limit": P.check_limit(ws, "upload"), "max_mb": P.plan_of(ws)["max_upload_mb"],
            "can_upload": may_upload(ws), "members_can_upload": members_can_upload(ws),
            "searchable": settings.org_knowledge_base}


def members_can_upload(ws: dict) -> bool:
    return (ws.get("settings") or {}).get("members_can_upload", True) is not False


def may_upload(ws: dict) -> bool:
    if ws["my_role"] == "super":
        return False
    return ws["my_role"] == "admin" or members_can_upload(ws)


@router.post("/workspace/files")
async def upload_file(file: UploadFile = File(...), user: dict | None = Depends(current_user)):
    ws = need_member(user, write=True)
    if not may_upload(ws):
        raise HTTPException(403, "In this workspace only admins can add documents, because every file "
                                 "changes the answers the whole team gets.")
    P.enforce(ws, "upload")
    name = Path(file.filename or "file").name[:200]
    require_clean(Path(name).stem.replace("_", " ").replace("-", " "), "file_name", user["id"], ws["id"])
    max_mb = P.plan_of(ws)["max_upload_mb"]
    data = await file.read(max_mb * 1024 * 1024 + 1)
    if len(data) > max_mb * 1024 * 1024:
        raise HTTPException(413, f"This file is larger than {max_mb} MB, the limit on your plan.")
    if not data:
        raise HTTPException(400, "The file is empty.")
    kind = real_type(data, name)
    if not kind:
        raise HTTPException(400, "Only PDF, Word (.docx) and text (.txt) files can be uploaded. "
                                 "This file's content is a different type.")
    root = _root(ws["id"])
    root.mkdir(parents=True, exist_ok=True)
    stored = root / secrets.token_hex(16)
    stored.write_bytes(data)
    fid = str(uuid.uuid4())
    with db.engine().begin() as c:
        c.execute(insert(db.uploaded_file).values(id=fid, workspace_id=ws["id"], uploaded_by=user["id"],
                                                  original_name=name, stored_path=str(stored.relative_to(settings.private_media_dir)),
                                                  file_type=kind, size_bytes=len(data), status="stored",
                                                  created_at=db.now()))
    db.audit("file_uploaded", kind, user["id"], "file", fid, ws["id"], {"size_bytes": len(data)})
    db.usage("upload", ws["id"])
    orgkb.enqueue(fid)                           # read and index in the background; the list shows the progress
    return {"id": fid, "name": name, "type": kind, "size_bytes": len(data), "status": "stored"}


def _scoped(fid: str, ws_id: str):
    with db.engine().connect() as c:
        return c.execute(select(db.uploaded_file).where(db.uploaded_file.c.id == fid,
                                                        db.uploaded_file.c.workspace_id == ws_id)).first()


@router.get("/workspace/files/{fid}/download")
async def download(fid: str, user: dict | None = Depends(current_user)):
    ws = need_member(user)
    r = _scoped(fid, ws["id"])
    path = Path(settings.private_media_dir) / (r.stored_path if r else "")
    if not r or not path.is_file():
        raise HTTPException(404, NOT_FOUND)
    return FileResponse(path, media_type=ALLOWED[r.file_type], filename=r.original_name,
                        headers={"Cache-Control": "no-store"})


@router.delete("/workspace/files/{fid}")
async def delete_file(fid: str, user: dict | None = Depends(current_user)):
    ws = need_member(user)
    r = _scoped(fid, ws["id"])
    if not r:
        raise HTTPException(404, NOT_FOUND)
    if ws["my_role"] not in ("admin", "super") and r.uploaded_by != user["id"]:
        raise HTTPException(403, "Members can delete only the files they uploaded.")
    (Path(settings.private_media_dir) / r.stored_path).unlink(missing_ok=True)
    with db.engine().begin() as c:
        c.execute(delete(db.uploaded_file).where(db.uploaded_file.c.id == fid))
    orgkb.remove_file(fid, ws["id"])             # its passages leave the organization's search at once
    db.audit("file_deleted", r.file_type, user["id"], "file", fid, ws["id"])
    return {"deleted": True}
