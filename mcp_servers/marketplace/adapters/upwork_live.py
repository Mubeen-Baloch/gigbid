"""Live Upwork backend: proxies to the official Upwork MCP server (https://mcp.upwork.com/mcp).

* Transport: MCP Streamable HTTP via langchain-mcp-adapters' MultiServerMCPClient, with the
  user's OAuth 2.1 access token (obtained by apps/api/auth/upwork_oauth.py, stored encrypted).
* Tool names come from config (marketplace.upwork_tools) and are checked against the live
  server's tool list on first use, so a renamed upstream tool fails loudly, not silently.
* Writes never submit: Upwork creates drafts the user confirms on Upwork itself, so
  `submit_proposal` returns `confirm_on_marketplace` instead of submitting.
* No browser automation, cookies or scraping: only the official MCP tools.
"""
from __future__ import annotations

import json
import time
from typing import Any

from agent import settings
from apps.api.auth import token_store
from mcp_servers.marketplace import schemas as s
from mcp_servers.marketplace.adapters.base import MarketplaceBackend, MarketplaceUnavailable


def _first(d: Any, *keys: str, default=None):
    for k in keys:
        if isinstance(d, dict) and d.get(k) is not None:
            return d[k]
    return default


def normalise_job(raw: dict) -> s.Job:
    """Upwork job payload -> our Job. Field names are read defensively (several shapes seen)."""
    budget = None
    amount = _first(raw, "budget", "amount", "fixedPrice")
    hourly = _first(raw, "hourlyBudgetMin", "hourly_min")
    if hourly is not None:
        budget = s.Budget(type="hourly", min=float(hourly), max=float(_first(raw, "hourlyBudgetMax", "hourly_max",
                                                                               default=hourly)))
    elif isinstance(amount, dict):
        budget = s.Budget(type="fixed", min=float(amount.get("amount", 0)), max=float(amount.get("amount", 0)))
    elif amount is not None:
        budget = s.Budget(type="fixed", min=float(amount), max=float(amount))
    skills = _first(raw, "skills", "requiredSkills", default=[]) or []
    skills = [x if isinstance(x, str) else _first(x, "name", "prettyName", default="") for x in skills]
    return s.Job(id=str(_first(raw, "id", "ciphertext", "jobId")), title=_first(raw, "title", default=""),
                 description=_first(raw, "description", "snippet", default=""), category=_first(raw, "category"),
                 skills=[x for x in skills if x], budget=budget, client_id=_first(raw, "clientId", "client_id"),
                 posted_at=_first(raw, "createdDateTime", "publishedOn", "posted_at"),
                 connects_cost=int(_first(raw, "connectPrice", "connects", default=0) or 0),
                 proposals_count=_first(raw, "totalApplicants", "proposals"), marketplace="upwork")


class UpworkLiveBackend(MarketplaceBackend):
    name = "upwork"

    def __init__(self) -> None:
        self.url = settings.get("marketplace.upwork_mcp_url")
        self.map = settings.get("marketplace.upwork_tools")
        self._tools: dict[str, dict[str, Any]] = {}

    def _token(self, user: str) -> str:
        cred = token_store.get(user, "upwork")
        if not cred:
            raise PermissionError("Upwork is not connected for this user (Settings -> Connected accounts)")
        if cred.get("expires_at") and cred["expires_at"] < time.time():
            raise PermissionError("Upwork token expired; reconnect in Settings")
        return cred["access_token"]

    async def _tools_for(self, user: str):
        if user not in self._tools:
            from langchain_mcp_adapters.client import MultiServerMCPClient
            client = MultiServerMCPClient({"upwork": {"transport": "streamable_http", "url": self.url,
                                                      "headers": {"Authorization": f"Bearer {self._token(user)}"}}})
            try:
                tools = await client.get_tools()
            except Exception as e:  # network/auth failure -> degraded mode upstream
                raise MarketplaceUnavailable(f"Upwork MCP unreachable: {e}") from e
            self._tools[user] = {t.name: t for t in tools}
            missing = sorted(set(self.map.values()) - set(self._tools[user]))
            if missing:
                raise RuntimeError(f"Upwork MCP no longer exposes {missing}; update marketplace.upwork_tools")
        return self._tools[user]

    async def _call(self, user: str, op: str, args: dict) -> Any:
        tool = (await self._tools_for(user))[self.map[op]]
        try:
            out = await tool.ainvoke(args)
        except Exception as e:
            raise MarketplaceUnavailable(f"Upwork tool {tool.name} failed: {e}") from e
        if isinstance(out, str):
            try:
                return json.loads(out)
            except ValueError:
                return {"text": out}
        if isinstance(out, list) and out and isinstance(out[0], dict) and "text" in out[0]:
            try:
                return json.loads(out[0]["text"])
            except ValueError:
                return {"text": out[0]["text"]}
        return out

    async def search_jobs(self, user, query, skills, category, since, limit):
        d = await self._call(user, "search_jobs", {"query": " ".join([query, *skills]).strip(), "limit": limit})
        rows = _first(d, "jobs", "results", "items", default=d if isinstance(d, list) else [])
        return s.JobList(jobs=[normalise_job(r) for r in rows][:limit])

    async def get_job(self, user, job_id):
        d = await self._call(user, "get_job", {"job_id": job_id})
        rows = _first(d, "jobs", "results", default=[d])
        return normalise_job(rows[0] if rows else {"id": job_id})

    async def get_client_history(self, user, client_id):
        return s.ClientHistory(id=client_id)  # Upwork exposes client stats on the job payload

    async def get_connects_balance(self, user):
        d = await self._call(user, "get_connects_balance", {})
        return s.ConnectsBalance(balance=int(_first(d, "connectsBalance", "connects", "availableConnects", default=0)))

    async def get_policy(self, user):
        return s.Policy(version="upwork-live", max_proposal_chars=5000, notes="Upwork rules; drafts confirmed on Upwork")

    async def list_threads(self, user):
        d = await self._call(user, "list_messages", {})
        rows = _first(d, "rooms", "threads", default=[])
        return [s.Thread(id=str(_first(r, "id", "roomId")), job_id=_first(r, "jobId")) for r in rows]

    async def list_messages(self, user, thread_id):
        d = await self._call(user, "list_messages", {"room_id": thread_id})
        rows = _first(d, "messages", "stories", default=[])
        return [s.Message(id=str(_first(m, "id", "storyId")),
                          sender="freelancer" if _first(m, "isMine", default=False) else "client",
                          body=_first(m, "message", "body", default=""), created_at=_first(m, "createdDateTime"))
                for m in rows]

    async def list_proposals(self, user):
        d = await self._call(user, "list_proposals", {})
        rows = _first(d, "proposals", "results", default=[])
        return [s.ProposalSummary(id=str(_first(p, "id")), job_id=str(_first(p, "jobId", default="")),
                                  status=str(_first(p, "status", default="unknown")).lower()) for p in rows]

    async def list_events(self, user, since_id):
        return []  # pipeline status is derived from list_proposals in live mode

    async def create_proposal_draft(self, user, inp):
        d = await self._call(user, "create_proposal_draft", {
            "action": "create_draft", "job_id": inp.job_id, "cover_letter": inp.cover_letter,
            "bid_amount": inp.bid_amount, "screening_answers": inp.screening_answers})
        return {"proposal_id": str(_first(d, "proposalId", "id", default="")), "status": "draft",
                "connects_cost": int(_first(d, "connects", default=0) or 0)}

    async def submit_proposal(self, user, inp):
        # Upwork requires the freelancer to confirm the draft on Upwork. We never submit for them.
        return {"proposal_id": inp.proposal_id, "status": "confirm_on_marketplace"}

    async def send_message(self, user, inp):
        d = await self._call(user, "send_message", {"room_id": inp.thread_id, "message": inp.body, "draft": True})
        return {"message_id": str(_first(d, "id", "storyId", default="")), "status": "confirm_on_marketplace"}
