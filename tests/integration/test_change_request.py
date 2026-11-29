"""Change request (2 Nov platform policy update, GigSim policy v2): absorbed with no agent code change.

v2 adds a 50% Connects surcharge on jobs with 20+ proposals and lowers the cover-letter limit
to 2,500 characters. The graph reads both from the marketplace's get_policy tool at intake.
"""
import math
import os

from agent import runner as R
from agent.context import make_deps
from agent.mcp_client import ToolGateway, static_sessions
from tests.helpers import mcp_sessions
from tests.integration.test_bid_graph import PROFILE, dev_jobs


async def test_policy_v2_surcharge_and_length_limit():
    job = next(j for j in dev_jobs() if j["gold"]["bid"] and not j["gold"]["has_injection"] and j["proposals_count"] >= 20)
    async with mcp_sessions(user="cr") as s, R.open_persistence(f"sqlite:///{os.environ['GIGBID_TMP']}/cr.sqlite") as (cp, st):
        world = s["world"]
        world.s.policy_version = "v2"
        try:
            out = await R.Runner(cp, st).start_bid(make_deps("cr", ToolGateway(static_sessions(s), user_id="cr"), PROFILE),
                                                   job["id"], force=True)
        finally:
            world.s.policy_version = "v1"
        p = out["interrupt"]
        assert out["values"]["policy"]["max_proposal_chars"] == 2500
        assert p["preview"]["connects_cost"] == math.ceil(job["connects_cost"] * 1.5)
        assert len(p["draft"]["cover_letter"]) <= 2500
        assert p["price"]["connects_cost"] == p["preview"]["connects_cost"]
