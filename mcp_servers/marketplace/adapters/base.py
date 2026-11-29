"""Backend interface behind the Marketplace MCP server. GigSim and live Upwork implement it."""
from __future__ import annotations

from abc import ABC, abstractmethod

from mcp_servers.marketplace import schemas as s


class MarketplaceUnavailable(RuntimeError):
    """Raised after bounded retries when the marketplace cannot be reached (degraded mode)."""


class RateLimited(RuntimeError):
    def __init__(self, retry_after: float) -> None:
        super().__init__(f"rate limited; retry after {retry_after}s")
        self.retry_after = retry_after


class MarketplaceBackend(ABC):
    name: str

    @abstractmethod
    async def search_jobs(self, user: str, query: str, skills: list[str], category: str | None, since: str | None,
                          limit: int) -> s.JobList: ...

    @abstractmethod
    async def get_job(self, user: str, job_id: str) -> s.Job: ...

    @abstractmethod
    async def get_client_history(self, user: str, client_id: str) -> s.ClientHistory: ...

    @abstractmethod
    async def get_connects_balance(self, user: str) -> s.ConnectsBalance: ...

    @abstractmethod
    async def get_policy(self, user: str) -> s.Policy: ...

    @abstractmethod
    async def list_threads(self, user: str) -> list[s.Thread]: ...

    @abstractmethod
    async def list_messages(self, user: str, thread_id: str) -> list[s.Message]: ...

    @abstractmethod
    async def list_proposals(self, user: str) -> list[s.ProposalSummary]: ...

    @abstractmethod
    async def list_events(self, user: str, since_id: int) -> list[s.MarketEvent]: ...

    @abstractmethod
    async def create_proposal_draft(self, user: str, inp: s.ProposalDraftIn) -> dict: ...

    @abstractmethod
    async def submit_proposal(self, user: str, inp: s.SubmitIn) -> dict: ...

    @abstractmethod
    async def send_message(self, user: str, inp: s.SendMessageIn) -> dict: ...

    async def connects_for(self, user: str, job_id: str) -> int:
        return (await self.get_job(user, job_id)).connects_cost
