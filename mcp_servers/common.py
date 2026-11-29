"""Shared plumbing for GigBid's MCP servers: bearer auth, trace-id propagation, run()."""
from __future__ import annotations

import hmac
import os
import sys

import uvicorn
from mcp.server.fastmcp import FastMCP
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from agent.observability import setup_logging, trace_id_var


class BearerAuth(BaseHTTPMiddleware):
    """Rejects HTTP requests without `Authorization: Bearer <MCP_<NAME>_TOKEN>`.

    The token is a service credential shared with the GigBid API/worker; per-user identity
    travels in tool arguments (`user_id`) and is checked again by each tool.
    """

    def __init__(self, app, token: str | None) -> None:
        super().__init__(app)
        self.token = token

    async def dispatch(self, request: Request, call_next):
        if request.url.path == "/healthz":
            return JSONResponse({"ok": True})
        if self.token:
            got = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
            if not hmac.compare_digest(got, self.token):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
        trace_id_var.set(request.headers.get("x-trace-id", ""))
        return await call_next(request)


def serve(mcp: FastMCP, name: str, default_port: int) -> None:
    """`python -m mcp_servers.<name>.server [stdio|http]` (default http)."""
    setup_logging()
    mode = sys.argv[1] if len(sys.argv) > 1 else os.getenv("MCP_TRANSPORT", "http")
    if mode == "stdio":
        mcp.run("stdio")
        return
    app = mcp.streamable_http_app()
    app.add_middleware(BearerAuth, token=os.getenv(f"MCP_{name.upper()}_TOKEN") or os.getenv("MCP_TOKEN"))
    uvicorn.run(app, host=os.getenv("MCP_HOST", "0.0.0.0"), port=int(os.getenv("MCP_PORT", default_port)))
