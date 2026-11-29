"""SSE bridge from LangGraph stream modes to the browser.

Runs (in the worker or in-process) persist every streamed event to run_events; this tails
that table, so the stream works across processes, resumes from Last-Event-ID after a
reconnect, and a page refresh replays the whole run instead of showing a spinner.
"""
from __future__ import annotations

import asyncio
import json

from fastapi import Request
from sqlalchemy import select
from sse_starlette.sse import EventSourceResponse

from apps.api import db


def event_stream(request: Request, user_id: str, thread_id: str, after: int = 0) -> EventSourceResponse:
    async def gen():
        last = after
        idle = 0
        while True:
            if await request.is_disconnected():
                return
            async with db.Session() as s:
                rows = (await s.scalars(select(db.RunEvent).where(
                    db.RunEvent.user_id == user_id, db.RunEvent.thread_id == thread_id, db.RunEvent.id > last)
                    .order_by(db.RunEvent.id).limit(200))).all()
            for r in rows:
                last = r.id
                yield {"id": str(r.id), "event": r.kind, "data": json.dumps(r.data, default=str)}
            idle = 0 if rows else idle + 1
            if idle and idle % 40 == 0:
                yield {"event": "ping", "data": "{}"}
            await asyncio.sleep(0.25 if rows else 0.5)
    return EventSourceResponse(gen())
