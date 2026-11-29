from tests.helpers import mcp_sessions


async def test_slots_skip_holds_and_holds_are_idempotent():
    async with mcp_sessions() as s:
        w = s["workspace"]
        base = {"user_id": "u1", "now": "2026-11-30T09:00:00+05:00", "max_slots": 3}
        slots = (await w.call_tool("free_slots", {"inp": base})).structuredContent["result"]
        assert len(slots) == 3
        hold = {"user_id": "u1", "start": slots[0]["start"], "end": slots[0]["end"], "title": "Interview",
                "idempotency_key": "hold-key-1"}
        h1 = (await w.call_tool("create_interview_hold", {"inp": hold})).structuredContent
        h2 = (await w.call_tool("create_interview_hold", {"inp": hold})).structuredContent
        assert h1["id"] == h2["id"]
        again = (await w.call_tool("free_slots", {"inp": base})).structuredContent["result"]
        assert slots[0]["start"] not in {x["start"] for x in again}


async def test_email_draft_never_sends():
    async with mcp_sessions() as s:
        d = (await s["workspace"].call_tool("create_email_draft", {"inp": {
            "user_id": "u1", "to": "client@example.com", "subject": "Interview", "body": "Hi",
            "idempotency_key": "email-key-1"}})).structuredContent
        assert d["id"].startswith("draft-")
