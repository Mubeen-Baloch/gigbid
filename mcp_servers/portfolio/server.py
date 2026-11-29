"""Portfolio MCP server (read-only). Usable from GigBid, Claude Desktop or Cursor.

    uvx --from gigbid-portfolio-mcp portfolio-mcp            # published package (see README)
    python -m mcp_servers.portfolio.server stdio             # local, for Claude Desktop
    python -m mcp_servers.portfolio.server http              # streamable HTTP on :8201/mcp
"""
from __future__ import annotations

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from mcp_servers.common import serve
from mcp_servers.portfolio import prompts, resources, tools

READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)

mcp = FastMCP("gigbid-portfolio", instructions=(
    "Read-only access to a freelancer's portfolio: CV, case studies, repo READMEs and code, client reviews and "
    "past proposals with outcomes. Use search_evidence to find proof for one job requirement at a time."))


@mcp.tool(annotations=READ, title="Search portfolio evidence")
def search_evidence(requirement: str, k: int = 5, filters: tools.EvidenceFilters | None = None,
                    tenant: str | None = None) -> tools.SearchEvidenceOut:
    """Find portfolio items that prove ONE job requirement (e.g. "Celery task queues", "Power BI dashboards").

    Call once per requirement rather than with a whole job post. Returns items with type, source, date and
    (for past proposals) outcome. `no_evidence=true` means the portfolio does not support the requirement:
    do not claim it.
    """
    return tools.search_evidence(requirement, max(1, min(k, 20)), filters, tenant)


@mcp.tool(annotations=READ, title="Get a case study")
def get_case_study(id: str, tenant: str | None = None) -> tools.CaseStudyOut:
    """Full text and metadata of one portfolio item by id (e.g. "cs:ai_ml_engineer:03"), plus related item ids."""
    return tools.get_case_study(id, tenant)


@mcp.tool(annotations=READ, title="List skills")
def list_skills(tenant: str | None = None) -> list[tools.SkillOut]:
    """Skills the portfolio can evidence, with how many items mention each and of which types."""
    return tools.list_skills(tenant)


resources.register(mcp)
prompts.register(mcp)

def main() -> None:
    """Console entry point (`gigbid-portfolio-mcp [stdio|http]`, default stdio for desktop hosts)."""
    import sys
    if len(sys.argv) == 1:
        sys.argv.append("stdio")
    serve(mcp, "portfolio", 8201)


if __name__ == "__main__":
    serve(mcp, "portfolio", 8201)
