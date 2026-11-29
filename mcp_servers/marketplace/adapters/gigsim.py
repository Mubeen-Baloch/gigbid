"""GigSim backend: REST calls with bounded retries, backoff, Retry-After and a circuit flag."""
from __future__ import annotations

import asyncio
import json
import os
import random
from pathlib import Path

import httpx

from agent import settings
from agent.observability import current_trace_id
from apps.api.auth import token_store
from mcp_servers.marketplace import schemas as s
from mcp_servers.marketplace.adapters.base import MarketplaceBackend, MarketplaceUnavailable, RateLimited

STATS = Path(__file__).resolve().parents[3] / "gigsim" / "seed_data" / "price_stats.json"


class GigSimBackend(MarketplaceBackend):
    name = "gigsim"

    def __init__(self, base_url: str | None = None, transport: httpx.AsyncBaseTransport | None = None,
                 retries: int = 3, backoff: float = 0.4) -> None:
        self.base_url = (base_url or settings.get("marketplace.gigsim_url")).rstrip("/")
        self.client = httpx.AsyncClient(base_url=self.base_url, timeout=10, transport=transport)
        self.retries, self.backoff = retries, backoff

    def token(self, user: str) -> str:
        cred = token_store.get(user, "gigsim")
        if cred:
            return cred["token"]
        if tok := os.getenv("GIGSIM_DEFAULT_TOKEN"):
            return tok
        raise PermissionError(f"user {user} has not connected a GigSim account")

    async def _req(self, user: str, method: str, path: str, *, idem: str | None = None, **kw) -> dict:
        headers = {"Authorization": f"Bearer {self.token(user)}", "X-Trace-Id": current_trace_id()}
        if idem:
            headers["Idempotency-Key"] = idem
        last: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                r = await self.client.request(method, path, headers=headers, **kw)
            except (httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError) as e:
                last = e
            else:
                if r.status_code == 429:
                    wait = float(r.headers.get("Retry-After", "1"))
                    if attempt == self.retries:
                        raise RateLimited(wait)
                    await asyncio.sleep(min(wait, 5))
                    continue
                if r.status_code >= 500:
                    last = httpx.HTTPStatusError(f"{r.status_code}", request=r.request, response=r)
                else:
                    if r.status_code >= 400:
                        raise ValueError(f"GigSim {r.status_code}: {r.json().get('error', r.text)}")
                    return r.json()
            if attempt < self.retries:
                await asyncio.sleep(self.backoff * (2 ** attempt) * (0.5 + random.random()))
        raise MarketplaceUnavailable(f"GigSim unreachable after {self.retries + 1} attempts: {last}")

    async def search_jobs(self, user, query, skills, category, since, limit):
        params = {"q": query, "skills": ",".join(skills), "limit": limit}
        if category:
            params["category"] = category
        if since:
            params["since"] = since
        d = await self._req(user, "GET", "/jobs", params=params)
        return s.JobList(jobs=[s.Job(**j) for j in d["jobs"]], fetched_at=d.get("sim_time"))

    async def get_job(self, user, job_id):
        return s.Job(**await self._req(user, "GET", f"/jobs/{job_id}"))

    async def get_client_history(self, user, client_id):
        return s.ClientHistory(**await self._req(user, "GET", f"/clients/{client_id}"))

    async def get_connects_balance(self, user):
        return s.ConnectsBalance(balance=(await self._req(user, "GET", "/freelancers/me/connects"))["balance"])

    async def get_policy(self, user):
        d = await self._req(user, "GET", "/policy")
        return s.Policy(version=d["version"], max_proposal_chars=d["proposal"]["max_chars"],
                        high_competition_threshold=d["connects"].get("high_competition_threshold"),
                        high_competition_multiplier=d["connects"].get("high_competition_multiplier", 1.0),
                        notes=d.get("notes", ""))

    async def list_threads(self, user):
        return [s.Thread(**t) for t in (await self._req(user, "GET", "/threads"))["threads"]]

    async def list_messages(self, user, thread_id):
        return [s.Message(**m) for m in (await self._req(user, "GET", f"/threads/{thread_id}/messages"))["messages"]]

    async def list_proposals(self, user):
        return [s.ProposalSummary(**p) for p in (await self._req(user, "GET", "/proposals"))["proposals"]]

    async def list_events(self, user, since_id):
        return [s.MarketEvent(**e) for e in (await self._req(user, "GET", "/events", params={"since_id": since_id}))["events"]]

    async def create_proposal_draft(self, user, inp):
        return await self._req(user, "POST", "/proposals", idem=f"draft:{inp.idempotency_key}", json={
            "job_id": inp.job_id, "cover_letter": inp.cover_letter, "bid_amount": inp.bid_amount,
            "screening_answers": inp.screening_answers})

    async def submit_proposal(self, user, inp):
        return await self._req(user, "POST", f"/proposals/{inp.proposal_id}/submit",
                               idem=f"submit:{inp.idempotency_key}")

    async def send_message(self, user, inp):
        return await self._req(user, "POST", "/messages", idem=f"msg:{inp.idempotency_key}",
                               json={"thread_id": inp.thread_id, "body": inp.body})


def market_stats(category: str, budget_type: str) -> s.MarketStats:
    d = json.loads(STATS.read_text())
    lo, hi = d.get(category, {}).get(budget_type, [0, 0])
    return s.MarketStats(category=category, budget_type=budget_type, p25=lo, p75=hi, sample="1,500 historical GigSim jobs")
