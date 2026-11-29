"""Client threads with suggested replies and interview slots."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from agent import runner as R
from apps.api import db
from apps.api.auth.security import current_user
from apps.api.schemas.models import AcceptedOut, DecisionIn, ThreadDetail, ThreadOut
from apps.api.services import services

router = APIRouter(prefix="/messages", tags=["messages"])


async def _latest_run_thread(user_id: str, thread_id: str) -> str | None:
    async with db.Session() as s:
        r = await s.scalar(select(db.Run.thread_id).where(db.Run.user_id == user_id, db.Run.kind == "conversation",
                                                          db.Run.thread_id.like(f"conv:{user_id}:{thread_id}%"))
                           .order_by(db.Run.id.desc()).limit(1))
    return r


@router.get("/threads", response_model=list[ThreadOut])
async def threads(user: db.User = Depends(current_user)):
    async with db.Session() as s:
        rows = (await s.scalars(select(db.Conversation).where(db.Conversation.user_id == user.id)
                                .order_by(db.Conversation.updated_at.desc()))).all()
    return [ThreadOut(thread_id=c.thread_id, job_id=c.job_id, status=c.status, intent=c.intent,
                      last_message=c.last_message, updated_at=c.updated_at,
                      run_thread=await _latest_run_thread(user.id, c.thread_id)) for c in rows]


@router.post("/sync", response_model=dict)
async def sync(user: db.User = Depends(current_user)):
    await services.enqueue("sync_user", user.id)
    return {"queued": True}


@router.get("/threads/{thread_id}", response_model=ThreadDetail)
async def thread(thread_id: str, user: db.User = Depends(current_user)):
    rt = await _latest_run_thread(user.id, thread_id) or R.conv_thread(user.id, thread_id)
    snap = await services.runner.snapshot("conversation", rt)
    msgs = (snap["values"] or {}).get("messages")
    if msgs is None:
        msgs = await services.gateway(user.id).call("liaison", "list_messages", {"user_id": user.id, "thread_id": thread_id})
    return ThreadDetail(thread_id=thread_id, messages=msgs, values=snap["values"] or {}, interrupt=snap["interrupt"],
                        run_thread=rt if snap["values"] else None)


@router.post("/threads/{thread_id}/draft", response_model=AcceptedOut)
async def draft(thread_id: str, user: db.User = Depends(current_user)):
    await services.enqueue("draft_reply", user.id, thread_id)
    return AcceptedOut(thread_id=R.conv_thread(user.id, thread_id), status="queued")


@router.post("/threads/{thread_id}/decision", response_model=AcceptedOut)
async def decide(thread_id: str, body: DecisionIn, user: db.User = Depends(current_user)):
    rt = await _latest_run_thread(user.id, thread_id)
    if not rt:
        raise HTTPException(404, "no reply drafted for this thread")
    snap = await services.runner.snapshot("conversation", rt)
    if not snap["interrupt"]:
        raise HTTPException(409, "this reply is not waiting for approval")
    await services.enqueue("resume_thread", user.id, "conversation", rt, body.model_dump(exclude_none=True))
    return AcceptedOut(thread_id=rt, status="resuming")
