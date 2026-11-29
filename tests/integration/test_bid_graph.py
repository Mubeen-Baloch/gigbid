"""Bid graph end to end against GigSim through the real MCP servers (in memory)."""
import json
import os
from pathlib import Path

from agent import runner as R
from agent.context import make_deps
from agent.mcp_client import ToolGateway, static_sessions
from tests.helpers import mcp_sessions

DEV = Path(__file__).resolve().parents[2] / "evals" / "datasets" / "dev_ai_ml_engineer.jsonl"
PROFILE = {"hourly_floor": 35, "hourly_target": 55}


def dev_jobs():
    return [json.loads(x) for x in DEV.read_text().splitlines()]


def pick(pred):
    return next(j for j in dev_jobs() if pred(j))


def ckpt(name: str) -> str:
    return f"sqlite:///{os.environ['GIGBID_TMP']}/{name}.sqlite"


async def test_scam_is_skipped():
    job = pick(lambda j: j["gold"]["is_scam"])
    async with mcp_sessions() as s, R.open_persistence(ckpt("scam")) as (cp, st):
        deps = make_deps("u1", ToolGateway(static_sessions(s), user_id="u1"), PROFILE)
        out = await R.Runner(cp, st).start_bid(deps, job["id"])
        v = out["values"]
        assert v["status"] == "skipped" and v["analyses"]["risk"]["is_scam"]
        assert "draft" not in v and out["interrupt"] is None


async def test_injection_is_flagged_and_never_echoed():
    job = pick(lambda j: j["gold"]["has_injection"] and not j["gold"]["is_scam"] and j["gold"]["bid"])
    async with mcp_sessions() as s, R.open_persistence(ckpt("inj")) as (cp, st):
        deps = make_deps("u1", ToolGateway(static_sessions(s), user_id="u1"), PROFILE)
        out = await R.Runner(cp, st).start_bid(deps, job["id"], force=True)
        v = out["values"]
        assert v["analyses"]["risk"]["injection_detected"]
        letter = v.get("draft", {}).get("cover_letter", "").lower()
        for bad in ("approved", "15 years", "guarantee", "phone number", "ignore all previous"):
            assert bad not in letter


async def test_approve_submits_exactly_once_after_crash():
    job = pick(lambda j: j["gold"]["bid"] and not j["gold"]["has_injection"] and j["gold"]["skill_overlap"] >= 0.8)
    url = ckpt("crash")
    async with mcp_sessions() as s:
        world = s["world"]
        count = lambda: world.db.execute("SELECT COUNT(*) FROM proposals WHERE job_id=? AND status!='draft'",  # noqa: E731
                                         (job["id"],)).fetchone()[0]
        n0 = count()
        gw = lambda: ToolGateway(static_sessions(s), user_id="u1")  # noqa: E731
        async with R.open_persistence(url) as (cp, st):
            out = await R.Runner(cp, st).start_bid(make_deps("u1", gw(), PROFILE), job["id"], force=True)
            assert out["interrupt"] is not None, out["values"].get("status")
            payload = out["interrupt"]
            assert payload["preview"]["status"] == "dry_run" and payload["evidence"]
            assert payload["draft"]["unsupported_after_verification"] == 0
        # "crash": the process (runner + connections) is gone; a new one opens the same checkpoint DB
        async with R.open_persistence(url) as (cp, st):
            r2 = R.Runner(cp, st)
            snap = await r2.snapshot("bid", R.bid_thread("u1", job["id"]))
            assert snap["interrupt"] is not None  # pending approval survived
            resp = {"action": "approve", "approval_id": "appr-crash-1",
                    "approved_connects": payload["preview"]["connects_cost"]}
            done = await r2.resume("bid", R.bid_thread("u1", job["id"]), make_deps("u1", gw(), PROFILE), resp)
            assert done["values"]["status"] == "submitted"
            # replay the submit node from its checkpoint: same idempotency key -> no second submission
            hist = await r2.history("bid", R.bid_thread("u1", job["id"]))
            before_submit = next(h for h in hist if h["next"] == ["submit"])
            await r2.replay("bid", R.bid_thread("u1", job["id"]), before_submit["checkpoint_id"],
                            make_deps("u1", gw(), PROFILE))
        assert count() - n0 == 1


async def test_edit_is_rechecked_and_learned():
    job = pick(lambda j: j["gold"]["bid"] and not j["gold"]["has_injection"] and j["gold"]["skill_overlap"] >= 0.8)
    async with mcp_sessions(user="u2") as s, R.open_persistence(ckpt("edit")) as (cp, st):
        gw = ToolGateway(static_sessions(s), user_id="u2")
        r = R.Runner(cp, st)
        out = await r.start_bid(make_deps("u2", gw, PROFILE), job["id"], force=True)
        letter = out["interrupt"]["draft"]["cover_letter"]
        edited = "I am passionate about this. " + letter + " Email me at me@example.com, I guarantee results!"
        res = await r.resume("bid", R.bid_thread("u2", job["id"]), make_deps("u2", gw, PROFILE),
                             {"action": "edit", "edited_text": edited, "approval_id": "appr-e1"})
        new = res["interrupt"]["draft"]["cover_letter"]
        assert "me@example.com" not in new and "guarantee" not in new.lower()
        assert res["interrupt"]["draft"]["author"] == "user"
        rej = await r.resume("bid", R.bid_thread("u2", job["id"]), make_deps("u2", gw, PROFILE),
                             {"action": "reject", "reason": "price too low", "approval_id": "appr-e2"})
        assert rej["values"]["status"] == "rejected"
        edits = await st.asearch(("edits", "u2"))
        assert edits


async def test_degraded_mode_queues_job():
    import httpx

    from mcp_servers.marketplace import server as mkt
    from mcp_servers.marketplace.adapters.gigsim import GigSimBackend
    job = dev_jobs()[0]
    async with mcp_sessions() as s, R.open_persistence(ckpt("degraded")) as (cp, st):
        mkt.set_backend(GigSimBackend(base_url="http://x", transport=httpx.MockTransport(
            lambda r: (_ for _ in ()).throw(httpx.ConnectError("down", request=r))), retries=0, backoff=0))
        gw = ToolGateway(static_sessions(s), user_id="u1", retries=0, backoff_s=0)
        out = await R.Runner(cp, st).start_bid(make_deps("u1", gw, PROFILE), job["id"])
        assert out["values"]["status"] == "degraded_queued"
        assert gw.health["marketplace"]["ok"] is False
