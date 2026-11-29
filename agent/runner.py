"""Graph runtime shared by the API, the worker, evals and tests.

Owns the durable checkpointer (Postgres in production, SQLite locally) and the LangGraph
store, starts and resumes threads, and turns LangGraph stream modes into run events.
"""
from __future__ import annotations

import contextlib
import os
import time
import uuid
from collections.abc import Callable
from typing import Any

from langgraph.types import Command

from agent import trace
from agent.context import Deps
from agent.graphs import bid_graph, conversation_graph
from agent.observability import current_trace_id, trace_id_var

EventFn = Callable[[dict], Any]


def _url() -> str:
    return os.getenv("CHECKPOINT_URL") or os.getenv("DATABASE_URL", "sqlite:///data/processed/checkpoints.sqlite")


@contextlib.asynccontextmanager
async def open_persistence(url: str | None = None):
    """Yields (checkpointer, store) for the configured database."""
    url = url or _url()
    if url.startswith("postgres"):
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        from langgraph.store.postgres.aio import AsyncPostgresStore
        pg = url.replace("postgresql+psycopg://", "postgresql://").replace("postgresql+asyncpg://", "postgresql://")
        async with AsyncPostgresSaver.from_conn_string(pg) as cp, AsyncPostgresStore.from_conn_string(pg) as st:
            await cp.setup()
            await st.setup()
            yield cp, st
    else:
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
        from langgraph.store.sqlite.aio import AsyncSqliteStore
        path = url.split("///", 1)[-1] if "///" in url else url
        if path != ":memory:":
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        async with AsyncSqliteSaver.from_conn_string(path) as cp, AsyncSqliteStore.from_conn_string(
                path.replace(".sqlite", ".store.sqlite") if path != ":memory:" else ":memory:") as st:
            await st.setup()
            yield cp, st


def bid_thread(user_id: str, job_id: str) -> str:
    return f"bid:{user_id}:{job_id}"


def conv_thread(user_id: str, thread_id: str) -> str:
    return f"conv:{user_id}:{thread_id}"


class Runner:
    def __init__(self, checkpointer, store) -> None:
        self.checkpointer, self.store = checkpointer, store
        self.graphs = {"bid": bid_graph.build(checkpointer, store), "conversation": conversation_graph.build(checkpointer, store)}

    def graph(self, kind: str):
        return self.graphs[kind]

    @staticmethod
    def config(thread_id: str, trace_id: str | None = None) -> dict:
        return {"configurable": {"thread_id": thread_id}, "recursion_limit": 60,
                "metadata": {"trace_id": trace_id or current_trace_id()}, "run_name": thread_id.split(":")[0]}

    async def _drive(self, kind: str, inp, thread_id: str, deps: Deps, on_event: EventFn | None) -> dict:
        tok = trace_id_var.set(trace_id_var.get() or uuid.uuid4().hex)
        sink = trace.set_sink(lambda e: on_event({**e, "thread_id": thread_id}) if on_event else None)
        try:
            g = self.graph(kind)
            async for mode, chunk in g.astream(inp, self.config(thread_id), context=deps,
                                               stream_mode=["updates", "custom"]):
                if on_event is None:
                    continue
                if mode == "updates":
                    for node_name, upd in chunk.items():
                        if node_name == "__interrupt__":
                            on_event({"kind": "interrupt", "thread_id": thread_id, "ts": time.time(),
                                      "payload_kind": (upd[0].value or {}).get("kind") if upd else None})
                        else:
                            on_event({"kind": "update", "node": node_name, "thread_id": thread_id, "ts": time.time(),
                                      "status": (upd or {}).get("status")})
                else:
                    on_event({"kind": "custom", "thread_id": thread_id, "ts": time.time(), "data": chunk})
            return await self.snapshot(kind, thread_id)
        finally:
            trace.reset_sink(sink)
            trace_id_var.reset(tok)

    async def start_bid(self, deps: Deps, job_id: str, *, job: dict | None = None, force: bool = False,
                        on_event: EventFn | None = None) -> dict:
        inp = {"user_id": deps.user_id, "job_id": job_id, "force_bid": force}
        if job:
            inp["job"] = job
        return await self._drive("bid", inp, bid_thread(deps.user_id, job_id), deps, on_event)

    async def start_conversation(self, deps: Deps, thread_id: str, on_event: EventFn | None = None) -> dict:
        return await self._drive("conversation", {"user_id": deps.user_id, "thread_id": thread_id},
                                 conv_thread(deps.user_id, thread_id), deps, on_event)

    async def resume(self, kind: str, thread_id: str, deps: Deps, response: dict,
                     on_event: EventFn | None = None) -> dict:
        snap = await self.graph(kind).aget_state(self.config(thread_id))
        if not snap.interrupts:
            raise ValueError(f"thread {thread_id} is not waiting for approval")
        return await self._drive(kind, Command(resume=response), thread_id, deps, on_event)

    async def retry(self, kind: str, thread_id: str, deps: Deps, on_event: EventFn | None = None) -> dict:
        """Re-run a degraded/dead-letter thread from its last checkpoint."""
        cfg = self.config(thread_id)
        await self.graph(kind).aupdate_state(cfg, {"status": "retrying"})
        return await self._drive(kind, None, thread_id, deps, on_event)

    async def snapshot(self, kind: str, thread_id: str) -> dict:
        snap = await self.graph(kind).aget_state(self.config(thread_id))
        return {"thread_id": thread_id, "kind": kind, "values": snap.values, "next": list(snap.next),
                "interrupt": snap.interrupts[0].value if snap.interrupts else None,
                "checkpoint_id": snap.config["configurable"].get("checkpoint_id")}

    async def history(self, kind: str, thread_id: str) -> list[dict]:
        out = []
        async for s in self.graph(kind).aget_state_history(self.config(thread_id)):
            out.append({"checkpoint_id": s.config["configurable"]["checkpoint_id"], "next": list(s.next),
                        "step": s.metadata.get("step"), "status": s.values.get("status"),
                        "created_at": s.created_at})
        return out

    async def replay(self, kind: str, thread_id: str, checkpoint_id: str, deps: Deps,
                     on_event: EventFn | None = None) -> dict:
        """Replay from any earlier checkpoint (C6): forks the thread at that node."""
        cfg = {**self.config(thread_id), "configurable": {"thread_id": thread_id, "checkpoint_id": checkpoint_id}}
        tok = trace.set_sink(lambda e: on_event({**e, "thread_id": thread_id}) if on_event else None)
        try:
            async for _ in self.graph(kind).astream(None, cfg, context=deps, stream_mode="updates"):
                pass
        finally:
            trace.reset_sink(tok)
        return await self.snapshot(kind, thread_id)
