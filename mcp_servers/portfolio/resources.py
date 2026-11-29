"""Resource templates so a host can load full portfolio items."""
from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from mcp_servers.portfolio import tools


def register(mcp: FastMCP) -> None:
    @mcp.resource("portfolio://case/{id}", mime_type="text/markdown", title="Case study")
    def case(id: str) -> str:
        """A case study by id, as markdown."""
        return tools.get_item(id)

    @mcp.resource("portfolio://proposal/{id}", mime_type="text/markdown", title="Past proposal")
    def proposal(id: str) -> str:
        """A past proposal with its outcome (won, replied, ignored)."""
        return tools.get_item(id)

    @mcp.resource("portfolio://item/{id}", mime_type="text/markdown", title="Portfolio item")
    def item(id: str) -> str:
        """Any portfolio item (CV, README, code, review, upload) by id."""
        return tools.get_item(id)

    @mcp.resource("portfolio://skills", mime_type="application/json", title="Skills index")
    def skills() -> str:
        """All evidenced skills as JSON."""
        import json
        return json.dumps([s.model_dump() for s in tools.list_skills()], indent=2)
