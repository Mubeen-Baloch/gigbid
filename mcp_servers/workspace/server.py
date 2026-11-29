"""Workspace MCP server: calendar slots, tentative interview holds and email drafts (A3).

Backed by a local mock calendar (SQLite) by default. The agent only ever sees these MCP
tools, so swapping in Google Calendar / Gmail means replacing `MockCalendar` only.

    python -m mcp_servers.workspace.server http     # :8203/mcp
"""
from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field
from sqlalchemy import Column, Float, MetaData, String, Table, Text, create_engine, select

from mcp_servers.common import serve

meta = MetaData()
events_t = Table("ws_events", meta, Column("id", String(40), primary_key=True), Column("user_id", String(64)),
                 Column("start", String(32)), Column("end", String(32)), Column("title", Text),
                 Column("status", String(16)), Column("idempotency_key", String(128), unique=True))
drafts_t = Table("ws_email_drafts", meta, Column("id", String(40), primary_key=True), Column("user_id", String(64)),
                 Column("to", Text), Column("subject", Text), Column("body", Text), Column("created_at", Float),
                 Column("idempotency_key", String(128), unique=True))


def _engine():
    from apps.api.auth.token_store import sync_url
    url = os.getenv("WORKSPACE_DB_URL") or sync_url("workspace")
    e = _engines.get(url)
    if e is None:
        e = _engines[url] = create_engine(url, future=True)
        meta.create_all(e)
    return e


_engines: dict = {}


class Slot(BaseModel):
    start: str
    end: str


class Hold(BaseModel):
    id: str
    start: str
    end: str
    title: str
    status: str = "tentative"


class EmailDraft(BaseModel):
    id: str
    to: str
    subject: str
    body: str


class FreeSlotsIn(BaseModel):
    user_id: str = Field(pattern=r"^[A-Za-z0-9_-]+$")
    days_ahead: int = Field(5, ge=1, le=21)
    duration_minutes: int = Field(30, ge=15, le=180)
    timezone: str = "Asia/Karachi"
    work_start_hour: int = Field(10, ge=0, le=23)
    work_end_hour: int = Field(18, ge=1, le=24)
    max_slots: int = Field(6, ge=1, le=20)
    now: str | None = Field(None, description="ISO time to compute from (tests); defaults to the real clock")


def free_slots_impl(inp: FreeSlotsIn) -> list[Slot]:
    tz = ZoneInfo(inp.timezone)
    now = datetime.fromisoformat(inp.now).astimezone(tz) if inp.now else datetime.now(tz)
    with _engine().connect() as c:
        busy = [(datetime.fromisoformat(r.start), datetime.fromisoformat(r.end)) for r in
                c.execute(select(events_t).where(events_t.c.user_id == inp.user_id, events_t.c.status != "cancelled"))]
    out: list[Slot] = []
    day = now.date()
    for _ in range(inp.days_ahead + 3):
        day += timedelta(days=1)
        if day.weekday() >= 5:
            continue
        t = datetime.combine(day, time(inp.work_start_hour), tz)
        end_of_day = datetime.combine(day, time(min(inp.work_end_hour, 23), 59 if inp.work_end_hour == 24 else 0), tz)
        while t + timedelta(minutes=inp.duration_minutes) <= end_of_day and len(out) < inp.max_slots:
            e = t + timedelta(minutes=inp.duration_minutes)
            if all(e <= b0 or t >= b1 for b0, b1 in busy):
                out.append(Slot(start=t.isoformat(), end=e.isoformat()))
                t += timedelta(hours=2)  # spread suggestions across the day
            else:
                t += timedelta(minutes=30)
        if len(out) >= inp.max_slots:
            break
    return out


mcp = FastMCP("gigbid-workspace", instructions="Calendar availability, tentative interview holds and email drafts.")


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def free_slots(inp: FreeSlotsIn) -> list[Slot]:
    """Free interview slots on weekdays within working hours, skipping existing events and holds."""
    return free_slots_impl(inp)


class HoldIn(BaseModel):
    user_id: str = Field(pattern=r"^[A-Za-z0-9_-]+$")
    start: str
    end: str
    title: str = Field(max_length=200)
    idempotency_key: str = Field(min_length=8, max_length=128)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def create_interview_hold(inp: HoldIn) -> Hold:
    """Place a TENTATIVE calendar hold for a proposed interview slot (no invite is sent)."""
    with _engine().begin() as c:
        row = c.execute(select(events_t).where(events_t.c.idempotency_key == inp.idempotency_key)).first()
        if row:
            return Hold(id=row.id, start=row.start, end=row.end, title=row.title, status=row.status)
        hid = f"hold-{uuid.uuid4().hex[:10]}"
        c.execute(events_t.insert().values(id=hid, user_id=inp.user_id, start=inp.start, end=inp.end, title=inp.title,
                                           status="tentative", idempotency_key=inp.idempotency_key))
    return Hold(id=hid, start=inp.start, end=inp.end, title=inp.title)


class EmailIn(BaseModel):
    user_id: str = Field(pattern=r"^[A-Za-z0-9_-]+$")
    to: str = Field(max_length=320)
    subject: str = Field(max_length=300)
    body: str = Field(max_length=10000)
    idempotency_key: str = Field(min_length=8, max_length=128)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def create_email_draft(inp: EmailIn) -> EmailDraft:
    """Save an email DRAFT (never sends). The user sends it from their own mail client."""
    with _engine().begin() as c:
        row = c.execute(select(drafts_t).where(drafts_t.c.idempotency_key == inp.idempotency_key)).first()
        if row:
            return EmailDraft(id=row.id, to=row.to, subject=row.subject, body=row.body)
        did = f"draft-{uuid.uuid4().hex[:10]}"
        c.execute(drafts_t.insert().values(id=did, user_id=inp.user_id, to=inp.to, subject=inp.subject, body=inp.body,
                                           created_at=datetime.now(UTC).timestamp(),
                                           idempotency_key=inp.idempotency_key))
    return EmailDraft(id=did, to=inp.to, subject=inp.subject, body=inp.body)


if __name__ == "__main__":
    serve(mcp, "workspace", 8203)
