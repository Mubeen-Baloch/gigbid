"""R&D question C: is the multi-agent design worth it?

(a) one ReAct agent holding all MCP tools, (b) a prebuilt supervisor (langgraph-supervisor)
with an analyst and a writer worker, (c) the hand-built bid graph. Same 50 dev jobs.
Reported: bid-or-skip accuracy, unsupported claims (via rag.verify against the portfolio),
compliance violations caught, tokens and latency. Needs a real model.

    GIGBID_PROFILE=open python -m evals.runners.compare_agents --limit 50
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import time
from pathlib import Path

from evals.runners.harness import isolate

isolate()

from agent import prompting, settings  # noqa: E402
from agent.nodes.drafting import enforce  # noqa: E402
from evals.runners.harness import environment, run_job  # noqa: E402
from evals.runners.rag_eval import load_dev  # noqa: E402
from rag.index.store import index_persona  # noqa: E402
from rag.retriever import run as retrieve  # noqa: E402
from rag.verify import verify  # noqa: E402


def parse_final(text: str) -> dict:
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}


def unsupported(persona: str, job: dict, letter: str) -> int:
    idx = index_persona(f"cmp-{persona}", persona)
    ev = retrieve(idx, f"{job['title']}\n{job['description']}", job["skills"], k=10).evidence
    return verify(letter, ev).unsupported_before if letter else 0


async def baseline_agents(persona: str, jobs: list[dict]):
    from langchain_mcp_adapters.tools import load_mcp_tools
    from langgraph.prebuilt import create_react_agent
    from langgraph_supervisor import create_supervisor

    from agent.llm import _chat
    async with environment(persona) as env:
        gw = env["deps"]().gateway
        tools = []
        for server in ("marketplace", "portfolio"):
            async with gw.provider(server) as s:
                tools += [t for t in await load_mcp_tools(s) if t.name not in {"submit_proposal", "send_message",
                                                                                "create_proposal_draft"}]
        model = _chat(settings.node_model("writer")["model"], 0.2)
        sys_prompt, _, _ = prompting.render("react_baseline")
        react = create_react_agent(model, tools, prompt=sys_prompt + f"\nuser_id is {env['user']}; tenant is {env['user']}.")
        analyst = create_react_agent(model, [t for t in tools if t.name in {"get_job", "get_client_history"}],
                                     name="analyst", prompt="Analyse the job and client; report scam signals.")
        writer = create_react_agent(model, [t for t in tools if t.name in {"search_evidence", "get_case_study"}],
                                    name="writer", prompt="Write a grounded proposal citing portfolio ids.")
        sup = create_supervisor([analyst, writer], model=model, prompt=sys_prompt).compile()
        out = {"react": [], "supervisor": []}
        for name, agent in (("react", react), ("supervisor", sup)):
            for j in jobs:
                t0 = time.perf_counter()
                try:
                    r = await agent.ainvoke({"messages": [("human", f"Job id: {j['id']}")]}, {"recursion_limit": 25})
                    msgs = r["messages"]
                    final = parse_final(msgs[-1].content)
                    toks = sum((getattr(m, "usage_metadata", None) or {}).get("total_tokens", 0) for m in msgs)
                except Exception as e:  # noqa: BLE001
                    final, toks = {"error": str(e)[:200]}, 0
                letter = final.get("cover_letter", "")
                out[name].append({"id": j["id"], "pred_bid": final.get("action") == "bid", "gold_bid": j["gold"]["bid"],
                                  "unsupported": unsupported(persona, j, letter),
                                  "violations": len([i for i in enforce(letter).issues]) if letter else 0,
                                  "tokens": toks, "latency_s": time.perf_counter() - t0})
        return out


async def graph_agent(persona: str, jobs: list[dict]):
    rows = []
    async with environment(persona) as env:
        for j in jobs:
            res = await run_job(env, j, tag=":cmp")
            v = res["values"]
            d = (v.get("draft") or {})
            rows.append({"id": j["id"], "pred_bid": (v.get("decision") or {}).get("action") == "bid",
                         "gold_bid": j["gold"]["bid"], "unsupported": d.get("unsupported_after_verification", 0) or 0,
                         "violations_caught": len((v.get("compliance") or {}).get("issues", [])),
                         "tokens": res["tokens"], "latency_s": res["latency_s"]})
    return rows


def summarise(rows):
    n = len(rows) or 1
    return {"n": len(rows), "bid_accuracy": round(sum(r["pred_bid"] == r["gold_bid"] for r in rows) / n, 4),
            "unsupported_per_job": round(sum(r["unsupported"] for r in rows) / n, 3),
            "violations": sum(r.get("violations", r.get("violations_caught", 0)) for r in rows),
            "tokens_per_job": round(sum(r["tokens"] for r in rows) / n, 1),
            "mean_latency_s": round(sum(r["latency_s"] for r in rows) / n, 2)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--persona", default="ai_ml_engineer")
    ap.add_argument("--limit", type=int, default=50)
    ap.add_argument("--out", default="evals/results/agent_comparison.json")
    a = ap.parse_args()
    if settings.config()["profile"] == "fake":
        raise SystemExit("needs a real model: set GIGBID_PROFILE=open and GROQ_API_KEY (the baselines have no rule-based fallback)")
    jobs = load_dev(a.persona, a.limit)
    base = asyncio.run(baseline_agents(a.persona, jobs))
    graph = asyncio.run(graph_agent(a.persona, jobs))
    res = {"model": settings.node_model("writer")["model"], "react": summarise(base["react"]),
           "supervisor": summarise(base["supervisor"]), "graph": summarise(graph),
           "rows": {"react": base["react"], "supervisor": base["supervisor"], "graph": graph}}
    Path(a.out).write_text(json.dumps(res, indent=2))
    print(json.dumps({k: v for k, v in res.items() if k != "rows"}, indent=2))


if __name__ == "__main__":
    main()
