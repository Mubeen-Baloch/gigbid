"""Pending approvals across proposals and messages (survive refreshes: read from checkpoints)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select

from agent import runner as R
from apps.api import db
from apps.api.auth.security import current_user
from apps.api.services import services

router = APIRouter(prefix="/approvals", tags=["approvals"])


@router.get("", response_model=list[dict])
async def pending(user: db.User = Depends(current_user)):
    async with db.Session() as s:
        jobs = (await s.scalars(select(db.Job).where(db.Job.user_id == user.id, db.Job.status == "awaiting_approval"))).all()
        convs = (await s.scalars(select(db.Conversation).where(db.Conversation.user_id == user.id,
                                                               db.Conversation.status == "awaiting_approval"))).all()
    out = []
    for j in jobs:
        snap = await services.runner.snapshot("bid", R.bid_thread(user.id, j.job_id))
        if snap["interrupt"]:
            out.append({"kind": "proposal", "job_id": j.job_id, "title": j.title, "thread_id": snap["thread_id"],
                        "connects": (snap["interrupt"].get("preview") or {}).get("connects_cost"),
                        "blocked": snap["interrupt"].get("blocked")})
    for c in convs:
        out.append({"kind": "message", "thread_id": c.thread_id, "intent": c.intent, "last_message": c.last_message})
    return out
