"""Agent run viewer: run list, detail, checkpoint history, replay, retry and the live SSE stream."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select

from agent.observability import trace_url
from apps.api import db
from apps.api.auth.security import current_user
from apps.api.schemas.models import AcceptedOut, ReplayIn, RunDetail, RunOut
from apps.api.services import services
from apps.api.streaming import event_stream

router = APIRouter(prefix="/runs", tags=["runs"])


def _own(user_id: str, thread_id: str) -> str:
    parts = thread_id.split(":")
    if len(parts) < 3 or parts[1] != user_id:
        raise HTTPException(404, "run not found")
    return "bid" if parts[0] == "bid" else "conversation"


def run_out(r: db.Run) -> RunOut:
    return RunOut(id=r.id, thread_id=r.thread_id, kind=r.kind, op=r.op, status=r.status, trace_id=r.trace_id,
                  started_at=r.started_at, ended_at=r.ended_at, tokens=r.tokens, usd=r.usd, trace_url=trace_url(r.trace_id))


@router.get("", response_model=list[RunOut])
async def runs(limit: int = 50, user: db.User = Depends(current_user)):
    async with db.Session() as s:
        rows = (await s.scalars(select(db.Run).where(db.Run.user_id == user.id).order_by(db.Run.id.desc()).limit(limit))).all()
    return [run_out(r) for r in rows]


@router.get("/{thread_id}", response_model=RunDetail)
async def run_detail(thread_id: str, user: db.User = Depends(current_user)):
    kind = _own(user.id, thread_id)
    snap = await services.runner.snapshot(kind, thread_id)
    async with db.Session() as s:
        rs = (await s.scalars(select(db.Run).where(db.Run.user_id == user.id, db.Run.thread_id == thread_id)
                              .order_by(db.Run.id))).all()
    hist = await services.runner.history(kind, thread_id)
    return RunDetail(thread_id=thread_id, values=snap["values"] or {}, interrupt=snap["interrupt"], next=snap["next"],
                     runs=[run_out(r) for r in rs], history=hist)


@router.get("/{thread_id}/events")
async def events(thread_id: str, request: Request, token: str = "", after: int = 0):
    """Server-Sent Events. EventSource cannot set headers, so the session token is a query parameter."""
    from apps.api.auth.security import user_from_token
    uid = user_from_token(token or request.headers.get("authorization", "").removeprefix("Bearer "))
    _own(uid, thread_id)
    last = int(request.headers.get("last-event-id") or after or 0)
    return event_stream(request, uid, thread_id, last)


@router.post("/{thread_id}/replay", response_model=AcceptedOut)
async def replay(thread_id: str, body: ReplayIn, user: db.User = Depends(current_user)):
    kind = _own(user.id, thread_id)
    deps = await services.deps(user.id)
    services.submit(services._run(user.id, kind, thread_id, "replay", lambda ev: services.runner.replay(
        kind, thread_id, body.checkpoint_id, deps, ev)))
    return AcceptedOut(thread_id=thread_id, status="replaying")


@router.post("/{thread_id}/retry", response_model=AcceptedOut)
async def retry(thread_id: str, user: db.User = Depends(current_user)):
    kind = _own(user.id, thread_id)
    deps = await services.deps(user.id)
    services.submit(services._run(user.id, kind, thread_id, "retry",
                                  lambda ev: services.runner.retry(kind, thread_id, deps, ev)))
    return AcceptedOut(thread_id=thread_id, status="retrying")
