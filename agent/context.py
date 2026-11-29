"""Runtime context injected into every node (LangGraph `context_schema`). Never checkpointed."""
from __future__ import annotations

from dataclasses import dataclass, field

from agent.marketplace_port import MarketplacePort
from agent.mcp_client import ToolGateway


@dataclass
class Deps:
    user_id: str
    gateway: ToolGateway
    port: MarketplacePort
    profile: dict = field(default_factory=dict)   # rates, floor, persona, autonomy, filters
    style_rules: list[str] = field(default_factory=list)


def make_deps(user_id: str, gateway: ToolGateway, profile: dict | None = None) -> Deps:
    from agent.marketplace_port import MCPMarketplacePort
    return Deps(user_id=user_id, gateway=gateway, port=MCPMarketplacePort(gateway), profile=profile or {})
