"""Fails when any MCP tool signature changes unintentionally.

Intentional change: `UPDATE_SNAPSHOTS=1 pytest tests/contract` and commit the new snapshot.
"""
import json
import os
from pathlib import Path

from mcp.shared.memory import create_connected_server_and_client_session as connect

from mcp_servers.marketplace.server import mcp as marketplace
from mcp_servers.portfolio.server import mcp as portfolio
from mcp_servers.workspace.server import mcp as workspace

SNAP = Path(__file__).parent / "snapshots" / "tools.json"


async def _surface() -> dict:
    out = {}
    for name, server in (("portfolio", portfolio), ("marketplace", marketplace), ("workspace", workspace)):
        async with connect(server) as s:
            tools = (await s.list_tools()).tools
            out[name] = {t.name: {"input": t.inputSchema, "output": t.outputSchema,
                                  "annotations": t.annotations.model_dump(exclude_none=True) if t.annotations else None}
                         for t in sorted(tools, key=lambda t: t.name)}
    return out


async def test_tool_schemas_match_snapshot():
    current = await _surface()
    if os.getenv("UPDATE_SNAPSHOTS") or not SNAP.exists():
        SNAP.write_text(json.dumps(current, indent=2, sort_keys=True) + "\n")
    expected = json.loads(SNAP.read_text())
    for server in expected:
        assert set(current[server]) == set(expected[server]), f"{server}: tools added/removed"
        for tool, spec in expected[server].items():
            assert current[server][tool] == spec, f"{server}.{tool} schema changed; update the snapshot if intended"
