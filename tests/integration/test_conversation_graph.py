"""Conversation graph: classify client replies, draft, approve, send exactly once."""
import os

import pytest

from agent import runner as R
from agent.context import make_deps
from agent.mcp_client import ToolGateway, static_sessions
from tests.helpers import mcp_sessions


def seed_thread(world, tid: str, body: str, freelancer="fl-ai_ml_engineer"):
    world.db.execute("INSERT OR REPLACE INTO threads VALUES(?,?,?,?,?,?)", (tid, freelancer, "cl-0001", "job-x", "p", "t"))
    world.db.execute("INSERT OR REPLACE INTO messages VALUES(?,?,?,?,?,?,?)", (f"{tid}-m1", tid, freelancer, "client", body, None, "t"))


@pytest.mark.parametrize("body,intent", [
    ("We'd like to schedule a 30 minute call this week. When are you free?", "interview_request"),
    ("Your rate is a bit above our budget. Could you do 40?", "negotiation"),
    ("Great, add me on WhatsApp and I'll pay via crypto.", "scam_signal"),
    ("How would you handle Qdrant scaling?", "question"),
])
async def test_intents_and_send(body, intent):
    tid = f"th-{intent}"
    async with mcp_sessions() as s, R.open_persistence(f"sqlite:///{os.environ['GIGBID_TMP']}/conv-{intent}.sqlite") as (cp, st):
        seed_thread(s["world"], tid, body)
        gw = ToolGateway(static_sessions(s), user_id="u1")
        r = R.Runner(cp, st)
        out = await r.start_conversation(make_deps("u1", gw, {"hourly_floor": 35}), tid)
        p = out["interrupt"]
        assert p["intent"]["intent"] == intent
        reply = p["reply"]["body"].lower()
        assert "whatsapp" not in reply and "@" not in reply
        if intent == "interview_request":
            assert p["slots"]
        resp = {"action": "approve", "approval_id": f"a-{intent}", "slot": (p["slots"] or [None])[0]}
        done = await r.resume("conversation", R.conv_thread("u1", tid), make_deps("u1", gw, {"hourly_floor": 35}), resp)
        assert done["values"]["status"] == "sent"
        n = s["world"].db.execute("SELECT COUNT(*) FROM messages WHERE thread_id=? AND sender='freelancer'", (tid,)).fetchone()[0]
        assert n == 1
