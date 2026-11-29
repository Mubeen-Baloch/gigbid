from tests.helpers import mcp_sessions


async def test_search_evidence_returns_metadata():
    async with mcp_sessions() as s:
        r = await s["portfolio"].call_tool("search_evidence", {"requirement": "RAG chatbot with Qdrant", "k": 3,
                                                               "tenant": "u1"})
        out = r.structuredContent
        assert not r.isError and 1 <= len(out["results"]) <= 3
        e = out["results"][0]
        assert {"type", "source", "date", "outcome", "id"} <= set(e)


async def test_filters_by_outcome():
    async with mcp_sessions() as s:
        r = await s["portfolio"].call_tool("search_evidence", {
            "requirement": "fintech", "k": 5, "tenant": "u1", "filters": {"types": ["proposal"], "outcome": "won"}})
        assert all(e["type"] == "proposal" and e["outcome"] == "won" for e in r.structuredContent["results"])


async def test_resources_and_prompts():
    async with mcp_sessions() as s:
        p = s["portfolio"]
        templates = {t.uriTemplate for t in (await p.list_resource_templates()).resourceTemplates}
        assert {"portfolio://case/{id}", "portfolio://proposal/{id}"} <= templates
        names = {x.name for x in (await p.list_prompts()).prompts}
        assert "answer_screening_question" in names


async def test_incremental_reindex_on_upload():
    from rag.ingest import tenant_store
    from rag.models import Item
    async with mcp_sessions() as s:
        p = s["portfolio"]
        before = await p.call_tool("search_evidence", {"requirement": "Zarquon quantum widget", "tenant": "u1"})
        tenant_store.add_item("u1", Item(id="upload:u1:z1", persona="u1", type="case_study", source="upload/z.md",
                                         title="Zarquon", text="I built a Zarquon quantum widget for a bank."))
        after = await p.call_tool("search_evidence", {"requirement": "Zarquon quantum widget", "tenant": "u1"})
        assert after.structuredContent["results"][0]["id"] == "upload:u1:z1"
        assert "upload:u1:z1" not in {e["id"] for e in before.structuredContent["results"]}
        assert before.structuredContent["no_evidence"]  # nothing supported it before the upload
