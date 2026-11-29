"""Idempotency ledger, append-only audit log and per-user rate limiter for the Marketplace server."""
from __future__ import annotations

import asyncio
import json
import os
import time
from functools import lru_cache

from sqlalchemy import Column, Float, Integer, MetaData, String, Table, Text, create_engine, event, select, text
from sqlalchemy.exc import IntegrityError

from agent.observability import mask_pii

meta = MetaData()
idem = Table("mcp_idempotency", meta,
             Column("key", String(160), primary_key=True), Column("user_id", String(64), nullable=False),
             Column("tool", String(64), nullable=False), Column("result", Text, nullable=False),
             Column("created_at", Float, nullable=False))
audit = Table("mcp_audit_log", meta,
              Column("id", Integer, primary_key=True, autoincrement=True), Column("ts", Float, nullable=False),
              Column("user_id", String(64)), Column("tool", String(64), nullable=False),
              Column("arguments", Text), Column("result", Text), Column("ok", Integer),
              Column("trace_id", String(64)))

APPEND_ONLY_SQLITE = [
    "CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON mcp_audit_log BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END",
    "CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON mcp_audit_log BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END",
]
APPEND_ONLY_PG = """
CREATE OR REPLACE FUNCTION audit_append_only() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'audit log is append-only'; END; $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS audit_no_change ON mcp_audit_log;
CREATE TRIGGER audit_no_change BEFORE UPDATE OR DELETE ON mcp_audit_log FOR EACH ROW EXECUTE FUNCTION audit_append_only();
"""


def db_url() -> str:
    from apps.api.auth.token_store import sync_url
    return os.getenv("MARKETPLACE_DB_URL") or sync_url("marketplace")


@lru_cache(maxsize=4)
def engine(url: str):
    if url.startswith("sqlite:///"):
        os.makedirs(os.path.dirname(url.removeprefix("sqlite:///")) or ".", exist_ok=True)
    e = create_engine(url, future=True, connect_args={"timeout": 30} if url.startswith("sqlite") else {})
    if url.startswith("sqlite"):
        @event.listens_for(e, "connect")
        def _wal(dbapi, _):  # noqa: ANN001
            dbapi.execute("PRAGMA journal_mode=WAL")
            dbapi.execute("PRAGMA busy_timeout=30000")
    meta.create_all(e)
    with e.begin() as c:
        if url.startswith("sqlite"):
            for stmt in APPEND_ONLY_SQLITE:
                c.execute(text(stmt))
        else:
            c.execute(text(APPEND_ONLY_PG))
    return e


def lookup(key: str, user: str) -> dict | None:
    with engine(db_url()).connect() as c:
        row = c.execute(select(idem.c.result).where(idem.c.key == key, idem.c.user_id == user)).first()
    return json.loads(row[0]) if row else None


def remember(key: str, user: str, tool: str, result: dict) -> dict:
    """Store the first result for a key; if another call won the race, return its result."""
    try:
        with engine(db_url()).begin() as c:
            c.execute(idem.insert().values(key=key, user_id=user, tool=tool, result=json.dumps(result),
                                           created_at=time.time()))
        return result
    except IntegrityError:
        return lookup(key, user) or result


def log(user: str | None, tool: str, args: dict, result: object, ok: bool, trace_id: str) -> None:
    with engine(db_url()).begin() as c:
        c.execute(audit.insert().values(ts=time.time(), user_id=user, tool=tool,
                                        arguments=json.dumps(mask_pii(args), default=str)[:8000],
                                        result=json.dumps(mask_pii(result), default=str)[:8000], ok=int(ok),
                                        trace_id=trace_id))


def recent_audit(user: str, limit: int = 50) -> list[dict]:
    with engine(db_url()).connect() as c:
        rows = c.execute(select(audit).where(audit.c.user_id == user).order_by(audit.c.id.desc()).limit(limit)).mappings()
        return [dict(r) for r in rows]


class UserRateLimiter:
    """Token bucket per user, set below the marketplace's own limit. Waits rather than failing."""

    def __init__(self, per_min: int, burst: int = 10) -> None:
        self.rate, self.burst = per_min / 60.0, burst
        self.state: dict[str, tuple[float, float]] = {}
        self.lock = asyncio.Lock()

    async def acquire(self, user: str) -> None:
        while True:
            async with self.lock:
                now = time.monotonic()
                tokens, last = self.state.get(user, (float(self.burst), now))
                tokens = min(self.burst, tokens + (now - last) * self.rate)
                if tokens >= 1:
                    self.state[user] = (tokens - 1, now)
                    return
                self.state[user] = (tokens, now)
                wait = (1 - tokens) / self.rate
            await asyncio.sleep(wait)
