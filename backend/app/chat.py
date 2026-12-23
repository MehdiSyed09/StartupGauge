"""Conversations: chat history and memory.

Memory strategy (keeps long chats accurate without sending everything to the model):
  * the last HISTORY_TURNS messages go with every question, so follow-ups like
    "what about an LLP?" keep their topic
  * older turns are folded into a short running summary (written by the AI when a key is set,
    otherwise a list of the earlier questions), so a long chat never overflows the model's context
  * each conversation belongs to one user AND to the organization it was held in. An answer may quote that organization's
    private files, so the chat is closed in every other organization, and to a member who has left
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, insert, select, update

from .auth import current_user
from .config import settings
from .store import db

router = APIRouter(prefix="/api", tags=["conversations"])


class RenameIn(BaseModel):
    title: str = Field(max_length=80)


def _place(user: dict) -> str | None:
    """The organization the user is working in now."""
    from .module1.workspaces import current_workspace
    return (current_workspace(user) or {}).get("id")


def _here(ws_id: str | None):
    """Chats of this organization, and those from before organizations existed."""
    col = db.conversations.c.workspace_id
    return col.is_(None) | (col == ws_id)


def _owned(c, cid: str, uid: str, ws_id: str | None):
    row = c.execute(select(db.conversations).where(db.conversations.c.id == cid, _here(ws_id))).first()
    if not row or row.user_id != uid:
        raise HTTPException(404, "Conversation not found.")
    return row


def start(user_id: str, first_question: str, ws_id: str | None = None) -> str:
    cid = str(uuid.uuid4())
    title = first_question.strip().split("\n")[0][:60] + ("..." if len(first_question) > 60 else "")
    with db.engine().begin() as c:
        c.execute(insert(db.conversations).values(id=cid, user_id=user_id, workspace_id=ws_id, title=title, summary="",
                                                  created_at=db.now(), updated_at=db.now()))
    return cid


def memory(cid: str, user_id: str, ws_id: str | None = None) -> tuple[list[dict], str]:
    """Recent turns + the running summary of older ones."""
    with db.engine().connect() as c:
        conv = _owned(c, cid, user_id, ws_id)
        rows = c.execute(select(db.messages.c.role, db.messages.c.content).where(db.messages.c.conversation_id == cid)
                         .order_by(db.messages.c.id.desc()).limit(settings.history_turns)).all()
    recent = [{"role": r.role, "content": r.content[:1500]} for r in reversed(rows)]
    return recent, conv.summary or ""


def save_turn(cid: str, question: str, answer: str, request_id: str) -> None:
    with db.engine().begin() as c:
        c.execute(insert(db.messages), [
            {"conversation_id": cid, "role": "user", "content": question, "request_id": request_id, "created_at": db.now()},
            {"conversation_id": cid, "role": "assistant", "content": answer, "request_id": request_id, "created_at": db.now()},
        ])
        c.execute(update(db.conversations).where(db.conversations.c.id == cid).values(updated_at=db.now()))


async def refresh_summary(cid: str) -> None:
    """Fold turns older than the recent window into the running summary."""
    from .llm import prompts
    from .llm.providers import CHAIN, parse_json
    with db.engine().connect() as c:
        rows = c.execute(select(db.messages.c.role, db.messages.c.content)
                         .where(db.messages.c.conversation_id == cid).order_by(db.messages.c.id)).all()
    if len(rows) <= settings.summary_after_turns:
        return
    older = rows[:-settings.history_turns]
    text = ""
    if CHAIN.configured():
        try:
            sysm, usr = prompts.summarise_chat([{"role": r.role, "content": r.content[:800]} for r in older])
            r = await CHAIN.generate(sysm, usr)
            text = str(parse_json(r.text).get("summary", ""))[:900]
        except Exception:  # noqa: BLE001
            text = ""
    if not text:      # offline: keep the earlier questions themselves
        qs = [r.content[:140] for r in older if r.role == "user"]
        text = "Earlier questions in this chat: " + " | ".join(qs[-8:])
    with db.engine().begin() as c:
        c.execute(update(db.conversations).where(db.conversations.c.id == cid).values(summary=text))


@router.get("/conversations")
async def list_conversations(user: dict | None = Depends(current_user)):
    if not user:
        return []
    place = _place(user)
    with db.engine().connect() as c:
        rows = c.execute(select(db.conversations.c.id, db.conversations.c.title, db.conversations.c.updated_at)
                         .where(db.conversations.c.user_id == user["id"], _here(place))
                         .order_by(db.conversations.c.updated_at.desc()).limit(50)).all()
    return [dict(r._mapping) for r in rows]


@router.get("/conversations/{cid}")
async def get_conversation(cid: str, user: dict | None = Depends(current_user)):
    if not user:
        raise HTTPException(401, "Please sign in.")
    place = _place(user)
    with db.engine().connect() as c:
        conv = _owned(c, cid, user["id"], place)
        msgs = c.execute(select(db.messages).where(db.messages.c.conversation_id == cid).order_by(db.messages.c.id)).all()
        traces = {}
        rids = [m.request_id for m in msgs if m.role == "assistant" and m.request_id]
        if rids:
            for r in c.execute(select(db.query_log.c.request_id, db.query_log.c.trace).where(
                    db.query_log.c.request_id.in_(rids), db.query_log.c.user_id == user["id"])):
                traces[r.request_id] = r.trace
    out = []
    for m in msgs:
        item = {"role": m.role, "content": m.content}
        if m.role == "assistant" and m.request_id in traces:
            item["result"] = traces[m.request_id]
        out.append(item)
    return {"id": conv.id, "title": conv.title, "summary": conv.summary, "messages": out}


@router.put("/conversations/{cid}")
async def rename_conversation(cid: str, body: RenameIn, user: dict | None = Depends(current_user)):
    if not user:
        raise HTTPException(401, "Please sign in.")
    place = _place(user)
    with db.engine().begin() as c:
        _owned(c, cid, user["id"], place)
        c.execute(update(db.conversations).where(db.conversations.c.id == cid).values(title=body.title.strip()[:80] or "Chat"))
    return {"ok": True}


@router.delete("/conversations/{cid}")
async def delete_conversation(cid: str, user: dict | None = Depends(current_user)):
    if not user:
        raise HTTPException(401, "Please sign in.")
    place = _place(user)
    with db.engine().begin() as c:
        _owned(c, cid, user["id"], place)
        c.execute(delete(db.messages).where(db.messages.c.conversation_id == cid))
        c.execute(delete(db.conversations).where(db.conversations.c.id == cid))
    return {"ok": True}
