"""Shared test fixtures: GigSim over an in-process ASGI transport, in-memory MCP sessions."""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import timedelta

import httpx

from apps.api.auth import token_store


def gigsim_backend(persona: str = "ai_ml_engineer", user: str = "u1", advance_days: float = 10):
    from gigsim import app as gs
    from mcp_servers.marketplace.adapters.gigsim import GigSimBackend
    w = gs.get_world()
    w.offset = timedelta(days=advance_days)
    token_store.put(user, "gigsim", {"token": f"sim-{persona}"})
    return GigSimBackend(base_url="http://gigsim", transport=httpx.ASGITransport(app=gs.app), backoff=0.01), w


@asynccontextmanager
async def mcp_sessions(persona: str = "ai_ml_engineer", user: str = "u1"):
    """Yields {server_name: ClientSession} for portfolio, marketplace and workspace, all in memory."""
    from mcp.shared.memory import create_connected_server_and_client_session as connect

    from mcp_servers.marketplace import server as mkt
    from mcp_servers.portfolio import server as pf
    from mcp_servers.workspace import server as ws
    from rag.ingest import tenant_store
    backend, world = gigsim_backend(persona, user)
    mkt.set_backend(backend)
    tenant_store.set_persona(user, persona)
    async with connect(pf.mcp) as p, connect(mkt.mcp) as m, connect(ws.mcp) as w:
        yield {"portfolio": p, "marketplace": m, "workspace": w, "world": world}
