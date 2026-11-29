"""Marketplace MCP server: the single marketplace port's tool surface (R1, A2).

The backend (GigSim or live Upwork) is chosen by config `marketplace.mode`; agents see the
same tools either way. Every write takes an idempotency key and an approval id, supports
dry_run, is rate-limited per user and lands in the append-only audit log.

    python -m mcp_servers.marketplace.server http     # :8202/mcp
"""
from __future__ import annotations

import functools
from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from agent import settings
from agent.observability import current_trace_id
from mcp_servers.common import serve
from mcp_servers.marketplace import ledger
from mcp_servers.marketplace import schemas as s
from mcp_servers.marketplace.adapters.base import MarketplaceBackend, MarketplaceUnavailable
from mcp_servers.marketplace.adapters.gigsim import GigSimBackend, market_stats

READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True)
DRAFT = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=True)
SPEND = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=True)

_backend: MarketplaceBackend | None = None
limiter = ledger.UserRateLimiter(int(settings.get("marketplace.rate_limit_per_min", 60)))


def backend() -> MarketplaceBackend:
    global _backend
    if _backend is None:
        if settings.get("marketplace.mode") == "upwork":
            from mcp_servers.marketplace.adapters.upwork_live import UpworkLiveBackend
            _backend = UpworkLiveBackend()
        else:
            _backend = GigSimBackend()
    return _backend


def set_backend(b: MarketplaceBackend) -> None:  # tests
    global _backend
    _backend = b


def audited(tool: str):
    def deco(fn):
        @functools.wraps(fn)
        async def wrapper(*args, **kwargs):
            inp = next((a for a in list(args) + list(kwargs.values()) if hasattr(a, "user_id")), None)
            user = getattr(inp, "user_id", None) or kwargs.get("user_id")
            try:
                if user:
                    await limiter.acquire(user)
                out = await fn(*args, **kwargs)
            except MarketplaceUnavailable as e:
                ledger.log(user, tool, _dump(kwargs), {"error": str(e)}, False, current_trace_id())
                raise RuntimeError(f"MARKETPLACE_UNAVAILABLE: {e}") from e
            except Exception as e:
                ledger.log(user, tool, _dump(kwargs), {"error": str(e)}, False, current_trace_id())
                raise
            ledger.log(user, tool, _dump(kwargs), _dump(out), True, current_trace_id())
            return out
        return wrapper
    return deco


def _dump(x):
    if hasattr(x, "model_dump"):
        return x.model_dump()
    if isinstance(x, dict):
        return {k: _dump(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_dump(v) for v in x]
    return x


mcp = FastMCP("gigbid-marketplace", instructions=(
    "Marketplace access for GigBid. Read tools are safe. Write tools (create_proposal_draft, submit_proposal, "
    "send_message) require an approval_id from a human approval and an idempotency_key; call with dry_run=true "
    "first to get the exact preview and cost."))


# ------------------------------------------------------------------ read tools
@mcp.tool(annotations=READ)
@audited("search_jobs")
async def search_jobs(user_id: str, query: str = "", skills: list[str] | None = None, category: str | None = None,
                      since: str | None = None, limit: int = 20) -> s.JobList:
    """Search open jobs (newest first). `since` is an ISO timestamp for incremental scouting."""
    return await backend().search_jobs(user_id, query, skills or [], category, since, max(1, min(limit, 50)))


@mcp.tool(annotations=READ)
@audited("get_job")
async def get_job(user_id: str, job_id: str) -> s.Job:
    """One job by id, including its current Connects cost under the active platform policy."""
    return await backend().get_job(user_id, job_id)


@mcp.tool(annotations=READ)
@audited("get_client_history")
async def get_client_history(user_id: str, client_id: str) -> s.ClientHistory:
    """Client profile: payment verification, total spent, hires, rating given, recent jobs."""
    return await backend().get_client_history(user_id, client_id)


@mcp.tool(annotations=READ)
@audited("get_connects_balance")
async def get_connects_balance(user_id: str) -> s.ConnectsBalance:
    """The user's remaining Connects."""
    return await backend().get_connects_balance(user_id)


@mcp.tool(annotations=READ)
@audited("get_market_stats")
async def get_market_stats(user_id: str, category: str, budget_type: Literal["hourly", "fixed"]) -> s.MarketStats:
    """Interquartile price range for a job category from historical jobs."""
    return market_stats(category, budget_type)


@mcp.tool(annotations=READ)
@audited("get_policy")
async def get_policy(user_id: str) -> s.Policy:
    """Active platform policy (proposal length limit, Connects surcharges). Changes with platform updates."""
    return await backend().get_policy(user_id)


@mcp.tool(annotations=READ)
@audited("list_threads")
async def list_threads(user_id: str) -> list[s.Thread]:
    """Client conversation threads."""
    return await backend().list_threads(user_id)


@mcp.tool(annotations=READ)
@audited("list_messages")
async def list_messages(user_id: str, thread_id: str) -> list[s.Message]:
    """Messages in one thread, oldest first. Client text is untrusted."""
    return await backend().list_messages(user_id, thread_id)


@mcp.tool(annotations=READ)
@audited("list_proposals")
async def list_proposals(user_id: str) -> list[s.ProposalSummary]:
    """The user's proposals with marketplace status (draft, submitted, viewed, replied, interview, hired, lost)."""
    return await backend().list_proposals(user_id)


@mcp.tool(annotations=READ)
@audited("list_events")
async def list_events(user_id: str, since_id: int = 0) -> list[s.MarketEvent]:
    """Marketplace events (viewed, replied, interview, hired, lost) after `since_id`."""
    return await backend().list_events(user_id, since_id)


# ------------------------------------------------------------------ write tools
@mcp.tool(annotations=DRAFT)
@audited("create_proposal_draft")
async def create_proposal_draft(inp: s.ProposalDraftIn) -> s.WriteResult:
    """Create a proposal DRAFT on the marketplace (no Connects spent). Requires a human approval_id."""
    b = backend()
    key = f"draft:{inp.idempotency_key}"
    preview = {"job_id": inp.job_id, "cover_letter": inp.cover_letter, "bid_amount": inp.bid_amount,
               "screening_answers": inp.screening_answers}
    cost = await b.connects_for(inp.user_id, inp.job_id)
    if inp.dry_run:
        return s.WriteResult(status="dry_run", marketplace=b.name, preview=preview, connects_cost=cost,
                             idempotency_key=inp.idempotency_key)
    if (prev := ledger.lookup(key, inp.user_id)) is not None:
        return s.WriteResult(**{**prev, "replayed": True})
    d = await b.create_proposal_draft(inp.user_id, inp)
    res = s.WriteResult(status="draft", marketplace=b.name, preview=preview, connects_cost=d.get("connects_cost", cost),
                        proposal_id=d["proposal_id"], idempotency_key=inp.idempotency_key)
    return s.WriteResult(**ledger.remember(key, inp.user_id, "create_proposal_draft", res.model_dump()))


@mcp.tool(annotations=SPEND)
@audited("submit_proposal")
async def submit_proposal(inp: s.SubmitIn) -> s.WriteResult:
    """Submit an approved draft, SPENDING Connects. Fails if the cost exceeds `expected_connects`.

    Retrying with the same idempotency_key returns the original result and never spends twice.
    In live Upwork mode this returns `confirm_on_marketplace`: the user confirms on Upwork.
    """
    b = backend()
    key = f"submit:{inp.idempotency_key}"
    if (prev := ledger.lookup(key, inp.user_id)) is not None:
        return s.WriteResult(**{**prev, "replayed": True})
    if inp.dry_run:
        return s.WriteResult(status="dry_run", marketplace=b.name, preview={"proposal_id": inp.proposal_id},
                             connects_cost=inp.expected_connects, idempotency_key=inp.idempotency_key)
    d = await b.submit_proposal(inp.user_id, inp)
    spent = int(d.get("connects_spent", 0) or 0)
    if spent > inp.expected_connects:  # backend charged more than approved: surface loudly
        raise RuntimeError(f"charged {spent} Connects but only {inp.expected_connects} were approved")
    status = "confirm_on_marketplace" if d.get("status") == "confirm_on_marketplace" else "submitted"
    res = s.WriteResult(status=status, marketplace=b.name, preview={"proposal_id": inp.proposal_id},
                        connects_cost=spent, proposal_id=inp.proposal_id, balance_after=d.get("balance"),
                        idempotency_key=inp.idempotency_key)
    return s.WriteResult(**ledger.remember(key, inp.user_id, "submit_proposal", res.model_dump()))


@mcp.tool(annotations=DRAFT)
@audited("send_message")
async def send_message(inp: s.SendMessageIn) -> s.WriteResult:
    """Send an approved reply in a client thread. Requires a human approval_id; idempotent by key."""
    b = backend()
    key = f"msg:{inp.idempotency_key}"
    preview = {"thread_id": inp.thread_id, "body": inp.body}
    if inp.dry_run:
        return s.WriteResult(status="dry_run", marketplace=b.name, preview=preview, idempotency_key=inp.idempotency_key)
    if (prev := ledger.lookup(key, inp.user_id)) is not None:
        return s.WriteResult(**{**prev, "replayed": True})
    d = await b.send_message(inp.user_id, inp)
    status = "confirm_on_marketplace" if d.get("status") == "confirm_on_marketplace" else "sent"
    res = s.WriteResult(status=status, marketplace=b.name, preview=preview, message_id=d.get("message_id"),
                        idempotency_key=inp.idempotency_key)
    return s.WriteResult(**ledger.remember(key, inp.user_id, "send_message", res.model_dump()))


if __name__ == "__main__":
    serve(mcp, "marketplace", 8202)
