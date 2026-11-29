"""Eval harness: runs the real graph against in-process MCP servers and GigSim (no network)."""
from __future__ import annotations

import contextlib
import os
import tempfile
import time
from datetime import timedelta

import httpx

from agent import runner as R
from agent.context import make_deps
from agent.mcp_client import ToolGateway, static_sessions
from apps.api.auth import token_store
from rag.ingest import tenant_store

PROFILES = {"ai_ml_engineer": {"hourly_floor": 35, "hourly_target": 55},
            "fullstack_web": {"hourly_floor": 25, "hourly_target": 45},
            "data_analyst": {"hourly_floor": 20, "hourly_target": 38}}


def isolate() -> str:
    """Point every store at a throwaway directory so evals never touch dev data."""
    tmp = tempfile.mkdtemp(prefix="gigbid-eval-")
    os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{tmp}/gigbid.sqlite")
    os.environ.setdefault("PORTFOLIO_STORE", f"{tmp}/portfolio")
    os.environ.setdefault("GIGSIM_DB", f"{tmp}/gigsim.sqlite")
    os.environ.setdefault("GIGSIM_ERROR_RATE", "0")
    os.environ.setdefault("GIGSIM_RATE_PER_MIN", "1000000")
    os.environ.setdefault("GIGSIM_BURST", "1000000")
    os.environ.setdefault("MARKETPLACE_RATE_PER_MIN", "100000")  # the eval user is not a real account
    os.environ.setdefault("CHECKPOINT_URL", f"sqlite:///{tmp}/ckpt.sqlite")
    return tmp


@contextlib.asynccontextmanager
async def environment(persona: str):
    from mcp.shared.memory import create_connected_server_and_client_session as connect

    from gigsim import app as gs
    from mcp_servers.marketplace import server as mkt
    from mcp_servers.marketplace.adapters.gigsim import GigSimBackend
    from mcp_servers.portfolio import server as pf
    from mcp_servers.workspace import server as ws
    user = f"eval-{persona}"
    w = gs.get_world()
    w.offset = max(w.offset, timedelta(days=10))
    token_store.put(user, "gigsim", {"token": f"sim-{persona}"})
    tenant_store.set_persona(user, persona)
    mkt.set_backend(GigSimBackend(base_url="http://gigsim", transport=httpx.ASGITransport(app=gs.app), backoff=0.01))
    async with connect(pf.mcp) as p, connect(mkt.mcp) as m, connect(ws.mcp) as s, R.open_persistence() as (cp, st):
        sessions = {"portfolio": p, "marketplace": m, "workspace": s}
        runner = R.Runner(cp, st)

        def deps():
            return make_deps(user, ToolGateway(static_sessions(sessions), user_id=user), PROFILES[persona])
        yield {"runner": runner, "deps": deps, "user": user, "world": w}


async def run_job(env, job: dict, *, force: bool = False, approve: bool = False, tag: str = "") -> dict:
    """Run one dev job through the bid graph; optionally auto-approve (eval-only; never in the product)."""
    t0 = time.perf_counter()
    jid = job["id"]
    deps = env["deps"]()
    tid = R.bid_thread(env["user"], f"{jid}{tag}")
    snap = await env["runner"]._drive("bid", {"user_id": env["user"], "job_id": jid, "force_bid": force}, tid, deps, None)
    if approve and snap["interrupt"]:
        p = snap["interrupt"]
        if not p.get("blocked"):
            snap = await env["runner"].resume("bid", tid, env["deps"](), {
                "action": "approve", "approval_id": f"eval-{jid}{tag}", "approved_connects": p["preview"]["connects_cost"]})
    v = snap["values"]
    usage = v.get("usage", [])
    return {"job_id": jid, "values": v, "interrupt": snap["interrupt"], "latency_s": time.perf_counter() - t0,
            "tokens": sum(u.get("input_tokens", 0) + u.get("output_tokens", 0) for u in usage),
            "usd": sum(u.get("usd", 0) for u in usage)}
