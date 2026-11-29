"""Application services shared by the API process and the worker.

Owns the graph Runner (durable checkpointer + store), MCP connectivity (Streamable HTTP in
production, in-process servers for single-container/dev/e2e), run bookkeeping and event
persistence (the SSE stream replays from run_events, so a refresh never loses progress).
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import time
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from agent import runner as R
from agent import settings
from agent.context import Deps, make_deps
from agent.mcp_client import ServerUnavailable, ToolGateway, http_sessions, static_sessions
from agent.memory import store as memory
from agent.nodes.scout import content_hash, scout
from agent.observability import current_trace_id, trace_id_var
from apps.api import db

log = logging.getLogger("gigbid.services")
STAGE = {"awaiting_approval": "drafted", "submitted": "submitted", "confirm_on_marketplace": "submitted",
         "rejected": "lost", "skipped": "skipped", "watch": "watch", "needs_attention": "attention",
         "dead_letter": "attention", "degraded_queued": "queued"}
DEFAULT_SETTINGS = {
    "hourly_floor": 30, "hourly_target": 50, "weekly_connects_budget": 80, "autonomy": "suggest",
    "saved_searches": [{"name": "Default", "query": "", "skills": [], "category": None}],
    "filters": {"min_fit": 0.0}, "marketplace": "gigsim", "timezone": "Asia/Karachi",
}


class Services:
    def __init__(self) -> None:
        self.stack = contextlib.AsyncExitStack()
        self.runner: R.Runner | None = None
        self.provider = None
        self.tasks: set[asyncio.Task] = set()
        self.health: dict[str, dict] = {}
        self.arq = None
        self.sem = asyncio.Semaphore(int(os.getenv("INLINE_CONCURRENCY", "3")))

    # ------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        await db.init_db()
        cp, st = await self.stack.enter_async_context(R.open_persistence())
        self.runner = R.Runner(cp, st)
        if os.getenv("MCP_MODE", "http") == "inprocess":
            self.provider = await self._inprocess_servers()
        else:
            self.provider = http_sessions()
        if os.getenv("TASK_BACKEND", "inline") == "arq":
            from arq import create_pool
            from arq.connections import RedisSettings
            self.arq = await create_pool(RedisSettings.from_dsn(os.getenv("REDIS_URL", "redis://redis:6379")))

    async def _inprocess_servers(self):
        from mcp.shared.memory import create_connected_server_and_client_session as connect

        from mcp_servers.marketplace import server as mkt
        from mcp_servers.portfolio import server as pf
        from mcp_servers.workspace import server as ws
        if os.getenv("GIGSIM_INPROCESS") == "1":
            import httpx

            from gigsim import app as gs
            from mcp_servers.marketplace.adapters.gigsim import GigSimBackend
            mkt.set_backend(GigSimBackend(base_url="http://gigsim", transport=httpx.ASGITransport(app=gs.app)))
        self._mkt_module = mkt
        sessions = {}
        for name, server in (("portfolio", pf.mcp), ("marketplace", mkt.mcp), ("workspace", ws.mcp)):
            sessions[name] = await self.stack.enter_async_context(connect(server))
        self._sessions = sessions
        return static_sessions(sessions)

    async def stop(self) -> None:
        for t in list(self.tasks):
            t.cancel()
        await self.stack.aclose()

    @property
    def store(self):
        return self.runner.store

    # ------------------------------------------------------------ settings & deps
    async def get_settings(self, user_id: str) -> dict:
        async with db.Session() as s:
            row = await s.get(db.UserSettings, user_id)
        return {**DEFAULT_SETTINGS, **(row.data if row else {})}

    async def put_settings(self, user_id: str, data: dict) -> dict:
        merged = {**(await self.get_settings(user_id)), **data}
        async with db.Session() as s:
            row = await s.get(db.UserSettings, user_id)
            if row:
                row.data = merged
            else:
                s.add(db.UserSettings(user_id=user_id, data=merged))
            await s.commit()
        return merged

    async def connects_spent_this_week(self, user_id: str) -> int:
        since = time.time() - 7 * 86400
        async with db.Session() as s:
            v = await s.scalar(select(func.coalesce(func.sum(db.Job.connects), 0)).where(
                db.Job.user_id == user_id, db.Job.stage.in_(["submitted", "viewed", "replied", "interview", "hired", "lost"]),
                db.Job.updated_at >= since, db.Job.proposal_id.is_not(None)))
        return int(v or 0)

    def gateway(self, user_id: str) -> ToolGateway:
        gw = ToolGateway(self.provider, user_id=user_id)
        gw.health = self.health  # shared, so the UI can show degraded mode
        return gw

    async def deps(self, user_id: str) -> Deps:
        st = await self.get_settings(user_id)
        spent = await self.connects_spent_this_week(user_id)
        prof = {**st, "weekly_connects_left": max(0, int(st["weekly_connects_budget"]) - spent)}
        return make_deps(user_id, self.gateway(user_id), prof)

    # ------------------------------------------------------------ runs
    async def _run(self, user_id: str, kind: str, thread_id: str, op: str, coro_fn) -> dict:
        trace_id = trace_id_var.get() or uuid.uuid4().hex
        trace_id_var.set(trace_id)
        async with db.Session() as s:
            run = db.Run(user_id=user_id, thread_id=thread_id, kind=kind, op=op, trace_id=trace_id)
            s.add(run)
            await s.commit()
            run_id = run.id
        buf: list[dict] = []
        done = asyncio.Event()

        async def flusher():
            while not done.is_set() or buf:
                if buf:
                    batch = buf[:]
                    del buf[:len(batch)]
                    async with db.Session() as s2:
                        s2.add_all([db.RunEvent(user_id=user_id, thread_id=thread_id, ts=e.get("ts", time.time()),
                                                kind=e.get("kind", "event"), data={**e, "run_id": run_id})
                                    for e in batch])
                        await s2.commit()
                await asyncio.sleep(0.15)
        ft = asyncio.create_task(flusher())
        buf.append({"kind": "run", "event": "start", "op": op, "ts": time.time(), "trace_id": trace_id})
        status, err, snap = "error", None, None
        try:
            snap = await coro_fn(buf.append)
            status = "awaiting_approval" if snap.get("interrupt") else snap["values"].get("status", "done")
            return snap
        except ServerUnavailable as e:
            status, err = "degraded_queued", str(e)
            raise
        except Exception as e:
            err = repr(e)[:2000]
            log.exception("run failed")
            raise
        finally:
            usage = (snap or {}).get("values", {}).get("usage", []) if snap else []
            buf.append({"kind": "run", "event": "end", "status": status, "ts": time.time(), "error": err})
            done.set()
            await ft
            async with db.Session() as s:
                run = await s.get(db.Run, run_id)
                run.status, run.ended_at, run.error = status, time.time(), err
                run.tokens = sum(u.get("input_tokens", 0) + u.get("output_tokens", 0) for u in usage)
                run.usd = round(sum(u.get("usd", 0) for u in usage), 6)
                await s.commit()
            if snap:
                await self._sync_job(user_id, kind, thread_id, snap)

    async def _sync_job(self, user_id: str, kind: str, thread_id: str, snap: dict) -> None:
        v = snap["values"]
        status = "awaiting_approval" if snap.get("interrupt") else v.get("status", "")
        async with db.Session() as s:
            if kind == "bid":
                job = await s.scalar(select(db.Job).where(db.Job.user_id == user_id, db.Job.job_id == v.get("job_id")))
                if job is None:
                    j = v.get("job") or {}
                    job = db.Job(user_id=user_id, job_id=v["job_id"], title=j.get("title", ""), category=j.get("category"),
                                 data=j, content_hash=content_hash(j) if j else "")
                    s.add(job)
                a = v.get("analyses") or {}
                job.status = status
                job.stage = STAGE.get(status, job.stage) if job.stage not in {"viewed", "replied", "interview", "hired"} else job.stage
                job.fit = (a.get("fit") or {}).get("fit_score", job.fit)
                job.risk = (a.get("risk") or {}).get("risk_score", job.risk)
                job.is_scam = int(bool((a.get("risk") or {}).get("is_scam")))
                job.action = (v.get("decision") or {}).get("action", job.action)
                job.price = (v.get("price") or {}).get("amount", job.price)
                job.connects = (v.get("job") or {}).get("connects_cost", job.connects)
                if v.get("job"):
                    job.data, job.title, job.category = v["job"], v["job"].get("title", ""), v["job"].get("category")
                if v.get("submission"):
                    job.proposal_id = v["submission"].get("proposal_id")
                if status == "rejected":
                    job.reject_reason = (v.get("approvals") or [{}])[-1].get("reason")
                job.updated_at = time.time()
            else:
                tid = v.get("thread_id")
                conv = await s.scalar(select(db.Conversation).where(db.Conversation.user_id == user_id,
                                                                    db.Conversation.thread_id == tid))
                if conv is None:
                    conv = db.Conversation(user_id=user_id, thread_id=tid)
                    s.add(conv)
                conv.status = status
                conv.intent = (v.get("intent") or {}).get("intent")
                msgs = v.get("messages") or []
                conv.last_message = msgs[-1]["body"][:500] if msgs else conv.last_message
                conv.updated_at = time.time()
            await s.commit()

    async def run_bid(self, user_id: str, job_id: str, force: bool = False) -> dict:
        deps = await self.deps(user_id)
        async with db.Session() as s:
            row = await s.scalar(select(db.Job).where(db.Job.user_id == user_id, db.Job.job_id == job_id))
        job = row.data if row and row.data.get("id") else None
        tid = R.bid_thread(user_id, job_id)
        existing = await self.runner.snapshot("bid", tid)
        if existing["values"] and not force:
            if existing["values"].get("status") in {"degraded_queued", "dead_letter"}:
                return await self._run(user_id, "bid", tid, "retry", lambda ev: self.runner.retry("bid", tid, deps, ev))
            return existing  # idempotent: never re-analyse a job that already has a thread
        if existing["values"] and force:
            tid_force = f"{tid}:force:{int(time.time())}"
            return await self._run(user_id, "bid", tid_force, "start", lambda ev: self.runner._drive(
                "bid", {"user_id": user_id, "job_id": job_id, "force_bid": True, **({"job": job} if job else {})},
                tid_force, deps, ev))
        return await self._run(user_id, "bid", tid, "start",
                               lambda ev: self.runner.start_bid(deps, job_id, job=job, force=force, on_event=ev))

    async def resume(self, user_id: str, kind: str, thread_id: str, response: dict) -> dict:
        if not thread_id.startswith(("bid:", "conv:")) or thread_id.split(":")[1] != user_id:
            raise PermissionError("thread does not belong to this user")
        deps = await self.deps(user_id)
        response = {"approval_id": f"appr-{uuid.uuid4().hex[:12]}", **response}
        return await self._run(user_id, kind, thread_id, "resume",
                               lambda ev: self.runner.resume(kind, thread_id, deps, response, ev))

    async def start_conversation(self, user_id: str, thread_id: str) -> dict:
        deps = await self.deps(user_id)
        tid = R.conv_thread(user_id, thread_id)
        snap = await self.runner.snapshot("conversation", tid)
        if snap["values"] and snap["values"].get("status") not in {"sent", "rejected", "degraded_queued", "dead_letter"}:
            return snap
        if snap["values"]:  # a new client message after a finished exchange: new sub-thread
            tid = f"{tid}:{int(time.time())}"
        return await self._run(user_id, "conversation", tid, "start", lambda ev: self.runner._drive(
            "conversation", {"user_id": user_id, "thread_id": thread_id}, tid, deps, ev))

    def submit(self, coro) -> None:
        """Fire-and-forget for TASK_BACKEND=inline (dev, tests, single container)."""
        async def limited():
            async with self.sem:
                try:
                    return await coro
                except Exception:  # noqa: BLE001 - recorded on the run row already
                    log.exception("background task failed")
        t = asyncio.create_task(limited())
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    async def enqueue(self, fn: str, *args) -> None:
        if self.arq is not None:
            await self.arq.enqueue_job(fn, *args, _job_id=f"{fn}:{':'.join(map(str, args))}")
            return
        from worker import tasks
        self.submit(getattr(tasks, fn)({"services": self}, *args))

    # ------------------------------------------------------------ scouting & events
    async def scout_user(self, user_id: str) -> dict:
        st = await self.get_settings(user_id)
        deps = await self.deps(user_id)
        async with db.Session() as s:
            ids = set((await s.scalars(select(db.Job.job_id).where(db.Job.user_id == user_id))).all())
            hashes = set((await s.scalars(select(db.Job.content_hash).where(db.Job.user_id == user_id))).all())
            cur = await s.get(db.Cursor, (user_id, "scout"))
        since = cur.value if cur and cur.value else None
        max_jobs = int(settings.get("scheduler.max_jobs_per_run", 25))
        new, dups = await scout(deps.port, st["saved_searches"], ids, hashes, since, max_jobs)
        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        async with db.Session() as s:
            for j in new + dups:
                h = j.pop("_content_hash")
                s.add(db.Job(user_id=user_id, job_id=j["id"], title=j.get("title", ""), category=j.get("category"),
                             data=j, content_hash=h, status="queued" if j in new else "duplicate",
                             stage="new" if j in new else "skipped", duplicate_of="content" if j not in new else None,
                             connects=j.get("connects_cost")))
            c = await s.get(db.Cursor, (user_id, "scout"))
            newest = max((j.get("posted_at") or "" for j in new + dups), default="") or since or ""
            if c:
                c.value = newest or c.value
            else:
                s.add(db.Cursor(user_id=user_id, name="scout", value=newest))
            await s.commit()
        for j in new:
            await self.enqueue("analyse_job", user_id, j["id"])
        return {"new": len(new), "duplicates": len(dups), "at": now}

    async def sync_events(self, user_id: str) -> dict:
        """Marketplace events -> pipeline stages, conversations and outcome memory."""
        gw = self.gateway(user_id)
        async with db.Session() as s:
            cur = await s.get(db.Cursor, (user_id, "events"))
        since = int(cur.value) if cur and cur.value else 0
        events = await gw.call("pipeline", "list_events", {"user_id": user_id, "since_id": since})
        order = ["submitted", "viewed", "replied", "interview", "hired"]
        outcomes = []
        async with db.Session() as s:
            for e in events:
                job = await s.scalar(select(db.Job).where(db.Job.user_id == user_id, db.Job.proposal_id == e["proposal_id"]))
                if not job:
                    continue
                if e["type"] == "lost" and job.stage not in {"replied", "interview", "hired"}:
                    job.stage = "lost"
                elif e["type"] in order and (job.stage not in order or order.index(e["type"]) > order.index(job.stage)):
                    job.stage = e["type"]
                job.updated_at = time.time()
                if e["type"] in {"replied", "hired", "lost"}:
                    outcomes.append(db.Outcome(user_id=user_id, job_id=job.job_id, proposal_id=e["proposal_id"],
                                               category=job.category, outcome=e["type"], features={}))
                since = max(since, int(e["id"]))
            s.add_all(outcomes)
            c = await s.get(db.Cursor, (user_id, "events"))
            if c:
                c.value = str(since)
            else:
                s.add(db.Cursor(user_id=user_id, name="events", value=str(since)))
            await s.commit()
        threads = await gw.call("pipeline", "list_threads", {"user_id": user_id})
        started = 0
        async with db.Session() as s:
            known = set((await s.scalars(select(db.Conversation.thread_id).where(db.Conversation.user_id == user_id))).all())
        for t in threads:
            if t["id"] not in known:
                await self.enqueue("draft_reply", user_id, t["id"])
                started += 1
        await self.promote_outcomes(user_id)
        return {"events": len(events), "new_threads": started}

    async def promote_outcomes(self, user_id: str) -> dict:
        async with db.Session() as s:
            rows = (await s.scalars(select(db.Outcome).where(db.Outcome.user_id == user_id))).all()
            jobs = {j.job_id: j for j in (await s.scalars(select(db.Job).where(db.Job.user_id == user_id))).all()}
        recs = []
        for o in rows:
            snap = await self.runner.snapshot("bid", R.bid_thread(user_id, o.job_id))
            d = (snap["values"] or {}).get("draft") or {}
            letter = d.get("cover_letter", "")
            recs.append({"category": o.category or (jobs.get(o.job_id).category if o.job_id in jobs else "other"),
                         "outcome": o.outcome, "words": len(letter.split()), "cited": letter.count("[E"),
                         "generic_opening": letter.lower().startswith(("dear", "hello", "hi "))})
        return await memory.save_outcomes(self.store, user_id, recs)

    async def marketplace_health(self, user_id: str) -> dict:
        gw = self.gateway(user_id)
        try:
            await gw.call("scout", "get_policy", {"user_id": user_id})
            return {"ok": True, "since": self.health.get("marketplace", {}).get("since")}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": str(e)[:300], "since": self.health.get("marketplace", {}).get("since")}


services = Services()


def week_start() -> float:
    now = datetime.now(UTC)
    return (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0).timestamp()


def trace_id() -> str:
    return current_trace_id()
