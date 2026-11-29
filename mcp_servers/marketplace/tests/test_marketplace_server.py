import pytest

from mcp_servers.marketplace import ledger
from tests.helpers import mcp_sessions


async def _first_job(m):
    r = await m.call_tool("search_jobs", {"user_id": "u1", "limit": 5})
    assert not r.isError, r.content
    return r.structuredContent["jobs"][0]


async def test_read_tools_and_annotations():
    async with mcp_sessions() as s:
        m = s["marketplace"]
        tools = {t.name: t for t in (await m.list_tools()).tools}
        assert tools["search_jobs"].annotations.readOnlyHint is True
        assert tools["submit_proposal"].annotations.destructiveHint is True
        assert tools["create_proposal_draft"].annotations.idempotentHint is True
        assert all(t.outputSchema for t in tools.values())
        job = await _first_job(m)
        assert "_gold" not in job and job["connects_cost"] > 0
        c = await m.call_tool("get_client_history", {"user_id": "u1", "client_id": job["client_id"]})
        assert "hidden" not in c.structuredContent


async def test_dry_run_then_exactly_once_submit():
    async with mcp_sessions() as s:
        m = s["marketplace"]
        job = await _first_job(m)
        letter = "You need a RAG system and I have shipped one for a fintech client using Qdrant and FastAPI. " * 2
        args = {"user_id": "u1", "job_id": job["id"], "cover_letter": letter, "bid_amount": 50,
                "idempotency_key": "thread-1:v1", "approval_id": "appr-1"}
        dry = (await m.call_tool("create_proposal_draft", {"inp": {**args, "dry_run": True}})).structuredContent
        assert dry["status"] == "dry_run" and dry["preview"]["cover_letter"] == letter
        assert dry["connects_cost"] == job["connects_cost"]
        d1 = (await m.call_tool("create_proposal_draft", {"inp": args})).structuredContent
        d2 = (await m.call_tool("create_proposal_draft", {"inp": args})).structuredContent
        assert d1["proposal_id"] == d2["proposal_id"] and d2["replayed"]
        bal0 = (await m.call_tool("get_connects_balance", {"user_id": "u1"})).structuredContent["balance"]
        sub = {"user_id": "u1", "proposal_id": d1["proposal_id"], "expected_connects": job["connects_cost"],
               "idempotency_key": "thread-1:v1", "approval_id": "appr-1"}
        r1 = (await m.call_tool("submit_proposal", {"inp": sub})).structuredContent
        r2 = (await m.call_tool("submit_proposal", {"inp": sub})).structuredContent
        bal1 = (await m.call_tool("get_connects_balance", {"user_id": "u1"})).structuredContent["balance"]
        assert r1["status"] == "submitted" and r2["replayed"]
        assert bal0 - bal1 == job["connects_cost"]  # spent once, not twice


async def test_write_requires_constraints():
    async with mcp_sessions() as s:
        r = await s["marketplace"].call_tool("create_proposal_draft", {"inp": {
            "user_id": "u1", "job_id": "x", "cover_letter": "too short", "bid_amount": -1,
            "idempotency_key": "k", "approval_id": "a"}})
        assert r.isError


async def test_audit_log_is_append_only():
    async with mcp_sessions() as s:
        await _first_job(s["marketplace"])
    rows = ledger.recent_audit("u1")
    assert rows and rows[0]["tool"]
    from sqlalchemy import text
    with pytest.raises(Exception):
        with ledger.engine(ledger.db_url()).begin() as c:
            c.execute(text("DELETE FROM mcp_audit_log"))


async def test_degraded_mode_when_marketplace_down():
    import httpx

    from mcp_servers.marketplace import server as mkt
    from mcp_servers.marketplace.adapters.gigsim import GigSimBackend

    def boom(request):
        raise httpx.ConnectError("down", request=request)
    async with mcp_sessions() as s:
        mkt.set_backend(GigSimBackend(base_url="http://gigsim", transport=httpx.MockTransport(boom), retries=1, backoff=0))
        r = await s["marketplace"].call_tool("search_jobs", {"user_id": "u1"})
        assert r.isError and "MARKETPLACE_UNAVAILABLE" in r.content[0].text
