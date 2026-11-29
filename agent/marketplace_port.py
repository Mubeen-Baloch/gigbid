"""The single marketplace port (R1). The graph talks only to this interface.

`MCPMarketplacePort` calls the Marketplace MCP server, whose backend adapter (GigSim or live
Upwork, mcp_servers/marketplace/adapters/) is selected by `marketplace.mode` in config.
Switching to live mode changes one config value; nothing in agent/ changes.
"""
from __future__ import annotations

from typing import Any, Protocol

from agent.mcp_client import ToolGateway


class MarketplacePort(Protocol):
    async def search_jobs(self, agent: str, **kw) -> list[dict]: ...
    async def get_job(self, agent: str, job_id: str) -> dict: ...
    async def get_client_history(self, agent: str, client_id: str) -> dict: ...
    async def get_connects_balance(self, agent: str) -> int: ...
    async def get_market_stats(self, agent: str, category: str, budget_type: str) -> dict: ...
    async def get_policy(self, agent: str) -> dict: ...
    async def list_threads(self, agent: str) -> list[dict]: ...
    async def list_messages(self, agent: str, thread_id: str) -> list[dict]: ...
    async def create_proposal_draft(self, agent: str, **kw) -> dict: ...
    async def submit_proposal(self, agent: str, **kw) -> dict: ...
    async def send_message(self, agent: str, **kw) -> dict: ...


class MCPMarketplacePort:
    def __init__(self, gateway: ToolGateway) -> None:
        self.gw = gateway
        self.user = gateway.user_id

    async def _c(self, agent: str, tool: str, **args: Any) -> Any:
        return await self.gw.call(agent, tool, {"user_id": self.user, **args})

    async def _w(self, agent: str, tool: str, **args: Any) -> Any:
        return await self.gw.call(agent, tool, {"inp": {"user_id": self.user, **args}})

    async def search_jobs(self, agent, **kw):
        return (await self._c(agent, "search_jobs", **kw))["jobs"]

    async def get_job(self, agent, job_id):
        return await self._c(agent, "get_job", job_id=job_id)

    async def get_client_history(self, agent, client_id):
        return await self._c(agent, "get_client_history", client_id=client_id)

    async def get_connects_balance(self, agent):
        return (await self._c(agent, "get_connects_balance"))["balance"]

    async def get_market_stats(self, agent, category, budget_type):
        return await self._c(agent, "get_market_stats", category=category, budget_type=budget_type)

    async def get_policy(self, agent):
        return await self._c(agent, "get_policy")

    async def list_threads(self, agent):
        return await self._c(agent, "list_threads")

    async def list_messages(self, agent, thread_id):
        return await self._c(agent, "list_messages", thread_id=thread_id)

    async def create_proposal_draft(self, agent, **kw):
        return await self._w(agent, "create_proposal_draft", **kw)

    async def submit_proposal(self, agent, **kw):
        return await self._w(agent, "submit_proposal", **kw)

    async def send_message(self, agent, **kw):
        return await self._w(agent, "send_message", **kw)
