"""MCP client layer (A6): MultiServerMCPClient setup, per-agent tool allowlists, timeouts,
bounded retries with backoff, server health for degraded mode, and trace events.

Agents never import a server or call HTTP: they call `gateway.call(agent, tool, args)`.
"""
from __future__ import annotations

import asyncio
import json
import os
import random
import time
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path
from typing import Any

from mcp import ClientSession

from agent import settings, trace
from agent.observability import current_trace_id, mask_pii, tracer

SNAPSHOT = Path(__file__).resolve().parents[1] / "tests" / "contract" / "snapshots" / "tools.json"


class ToolError(RuntimeError):
    pass


class ToolNotAllowed(ToolError):
    pass


class ServerUnavailable(ToolError):
    """The server (or the marketplace behind it) is down after retries: degraded mode."""

    def __init__(self, server: str, msg: str) -> None:
        super().__init__(f"{server} unavailable: {msg}")
        self.server = server


def static_tool_map() -> dict[str, str]:
    try:
        snap = json.loads(SNAPSHOT.read_text())
        return {tool: server for server, tools in snap.items() for tool in tools}
    except FileNotFoundError:
        return {}


SessionProvider = Callable[[str], AbstractAsyncContextManager[ClientSession]]


class ToolGateway:
    def __init__(self, provider: SessionProvider, *, user_id: str, timeout_s: float | None = None,
                 retries: int | None = None, backoff_s: float | None = None) -> None:
        cfg = settings.get("mcp")
        self.provider = provider
        self.user_id = user_id
        self.timeout = timeout_s or cfg["timeout_s"]
        self.retries = cfg["retries"] if retries is None else retries
        self.backoff = cfg["backoff_s"] if backoff_s is None else backoff_s
        self.allow: dict[str, list[str]] = cfg["allowlists"]
        self.tool_server = static_tool_map()
        self.health: dict[str, dict] = {}

    def allowed(self, agent: str) -> list[str]:
        return list(self.allow.get(agent, []))

    def _mark(self, server: str, ok: bool, err: str | None = None) -> None:
        prev = self.health.get(server, {})
        self.health[server] = {"ok": ok, "error": err, "since": prev.get("since") if prev.get("ok") == ok else time.time()}

    async def call(self, agent: str, tool: str, args: dict[str, Any]) -> Any:
        if tool not in self.allow.get(agent, []):
            raise ToolNotAllowed(f"agent {agent!r} may not call {tool!r}")
        server = self.tool_server.get(tool)
        if not server:
            raise ToolError(f"unknown tool {tool!r}")
        t0 = time.perf_counter()
        last = ""
        with tracer().start_as_current_span(f"mcp.{server}.{tool}") as span:
            span.set_attribute("gigbid.agent", agent)
            span.set_attribute("mcp.args", json.dumps(mask_pii(args), default=str)[:2000])
            for attempt in range(self.retries + 1):
                try:
                    async with asyncio.timeout(self.timeout):
                        async with self.provider(server) as s:
                            r = await s.call_tool(tool, args, meta={"trace_id": current_trace_id()})
                    if r.isError:
                        text = " ".join(getattr(c, "text", "") for c in r.content)
                        if "MARKETPLACE_UNAVAILABLE" in text:
                            raise ServerUnavailable(server, text)
                        raise ToolError(f"{tool}: {text[:500]}")
                    out = r.structuredContent
                    if isinstance(out, dict) and set(out) == {"result"}:
                        out = out["result"]
                    if out is None:
                        out = " ".join(getattr(c, "text", "") for c in r.content)
                    self._mark(server, True)
                    trace.emit("tool", agent=agent, tool=tool, server=server, args=args,
                               result=_brief(out), ok=True, latency_s=round(time.perf_counter() - t0, 4))
                    return out
                except (ServerUnavailable, TimeoutError, OSError, ConnectionError) as e:
                    last = str(e) or type(e).__name__
                except ToolError as e:
                    trace.emit("tool", agent=agent, tool=tool, server=server, args=args, error=str(e), ok=False)
                    raise
                except Exception as e:  # transport errors from the MCP client surface as generic exceptions
                    last = f"{type(e).__name__}: {e}"
                if attempt < self.retries:
                    await asyncio.sleep(self.backoff * (2 ** attempt) * (0.5 + random.random()))
            self._mark(server, False, last)
            trace.emit("tool", agent=agent, tool=tool, server=server, args=args, error=last, ok=False)
            span.set_attribute("error", last[:500])
            raise ServerUnavailable(server, last)


def _brief(x: Any) -> Any:
    s = json.dumps(x, default=str)
    return x if len(s) < 4000 else {"truncated": s[:4000]}


# ------------------------------------------------------------------ providers
def static_sessions(sessions: dict[str, ClientSession]) -> SessionProvider:
    """Already-open sessions (in-memory servers in tests, or long-lived connections)."""
    @asynccontextmanager
    async def provider(server: str):
        if server not in sessions:
            raise ServerUnavailable(server, "not connected")
        yield sessions[server]
    return provider


def multiserver_client():
    """MultiServerMCPClient over Streamable HTTP with service bearer tokens and trace headers."""
    from langchain_mcp_adapters.client import MultiServerMCPClient
    conns = {}
    for name, spec in settings.get("mcp.servers").items():
        if spec.get("optional") and not os.getenv(spec.get("token_env") or "", ""):
            continue
        token = os.getenv(spec["token_env"]) if spec.get("token_env") else (
            os.getenv(f"MCP_{name.upper()}_TOKEN") or os.getenv("MCP_TOKEN"))
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        conns[name] = {"transport": "streamable_http", "url": spec["url"], "headers": headers,
                       "timeout": __import__("datetime").timedelta(seconds=settings.get("mcp.timeout_s"))}
    return MultiServerMCPClient(conns)


def http_sessions() -> SessionProvider:
    client = multiserver_client()

    @asynccontextmanager
    async def provider(server: str):
        async with client.session(server) as s:
            yield s
    return provider


def gateway_for(user_id: str, provider: SessionProvider | None = None) -> ToolGateway:
    return ToolGateway(provider or http_sessions(), user_id=user_id)
