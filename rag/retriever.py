"""Retriever factory: the variant is chosen by config (rag.variant), never hard-coded.

    from rag.retriever import retrieve
    result = retrieve(tenant, job_text, requirements, variant="best")
"""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent import settings
from rag.index.store import PortfolioIndex, get_index
from rag.models import Evidence
from rag.variants import (  # noqa: F401  (registers components)
    v0_naive,
    v1_decompose,
    v2_hybrid,
    v3_rerank,
    v4_outcome,
    v5_multivector,
    v6_contextual,
    v7_hyde,
    v8_corrective,
)
from rag.variants.base import INDEX, POST, QUERY, REGISTRY, RETRIEVE, RunState, rrf

RUNNERS = {"dense": v0_naive.run_dense, "hybrid": v2_hybrid.run_hybrid, "multivector": v5_multivector.run_multivector}


@dataclass
class RetrievalResult:
    evidence: list[Evidence]
    by_requirement: dict[str, list[Evidence]] = field(default_factory=dict)
    no_evidence: list[str] = field(default_factory=list)
    variant: str = ""
    notes: dict[str, Any] = field(default_factory=dict)


RESULTS = Path(__file__).resolve().parents[1] / "evals" / "results" / "rag_variants.json"


def shipped_variant() -> str:
    """R6: `variant: auto` ships whichever pipeline scored best nDCG@10 in the last committed eval."""
    try:
        summary = json.loads(RESULTS.read_text())["summary"]
        return max(summary, key=lambda v: summary[v]["ndcg@10"])
    except (FileNotFoundError, KeyError, ValueError):
        return "v8"


def resolve_variant(variant: str | None) -> str:
    v = variant or settings.get("rag.variant", "auto")
    return shipped_variant() if v == "auto" else v


def pipeline_for(variant: str) -> list[str]:
    pipes = settings.get("rag.pipelines")
    if variant not in pipes:
        raise ValueError(f"unknown RAG variant {variant!r}; known: {sorted(pipes)}")
    return pipes[variant]


def _to_evidence(index: PortfolioIndex, item_id: str, snippet: str, score: float, req: str | None) -> Evidence:
    it = index.items[item_id]
    return Evidence(item_id=it.id, type=it.type, source=it.source, title=it.title, project=it.project, date=it.date,
                    outcome=it.outcome, skills=it.skills, snippet=snippet[:600], score=round(score, 4), requirement=req)


def run(index: PortfolioIndex, job_text: str, requirements: list[str] | None = None, *, variant: str | None = None,
        k: int | None = None, generate=None, types: list[str] | None = None) -> RetrievalResult:
    variant = resolve_variant(variant)
    comps = pipeline_for(variant)
    st = RunState(index=index, job_text=job_text, requirements=list(requirements or []), k=k or settings.get("rag.k", 8),
                  cfg=settings.get("rag"), generate=generate)
    for stage in (QUERY, INDEX, RETRIEVE):
        for name in comps:
            s, fn = REGISTRY[name]
            if s == stage:
                fn(st)
    if not st.queries:
        st.queries = [(job_text, None)]
    runner = RUNNERS[st.retriever]
    for qi, (q, req) in enumerate(st.queries):
        cands = runner(st, qi, q, req)
        if types:
            cands = [c for c in cands if c.chunk.meta.get("type") in types]
        st.per_query[qi] = cands
    for name in comps:
        s, fn = REGISTRY[name]
        if s == POST:
            fn(st)

    # collapse chunks -> items per query (best chunk wins), then fuse across queries with RRF
    per_req: dict[str, list[Evidence]] = {}
    ranked_lists: list[list[tuple[str, float]]] = []
    best_snip: dict[str, tuple[float, str, str | None]] = {}
    for qi, cands in st.per_query.items():
        seen: dict[str, float] = {}
        for c in cands:
            if c.chunk.item_id not in seen:
                seen[c.chunk.item_id] = c.score
                if c.chunk.item_id not in best_snip or c.score > best_snip[c.chunk.item_id][0]:
                    best_snip[c.chunk.item_id] = (c.score, c.chunk.raw, c.requirement)
        lst = sorted(seen.items(), key=lambda x: -x[1])
        ranked_lists.append(lst)
        req = st.queries[qi][1]
        if req:
            per_req[req] = [_to_evidence(index, i, next(c.chunk.raw for c in cands if c.chunk.item_id == i), s, req)
                            for i, s in lst[:3]]
    fused = rrf(ranked_lists, k=st.cfg.get("rrf_k", 60)) if len(ranked_lists) > 1 else dict(ranked_lists[0]) if ranked_lists else {}
    order = sorted(fused.items(), key=lambda x: -x[1])[: st.k]
    ev = [_to_evidence(index, i, best_snip[i][1], s, best_snip[i][2]) for i, s in order]
    return RetrievalResult(evidence=ev, by_requirement=per_req, no_evidence=st.notes.get("no_evidence", []),
                           variant=variant, notes={k: v for k, v in st.notes.items() if k != "no_evidence"})


def retrieve(tenant: str, job_text: str, requirements: list[str] | None = None, **kw) -> RetrievalResult:
    return run(get_index(tenant), job_text, requirements, **kw)


def group_by_project(evidence: list[Evidence]) -> dict[str, list[Evidence]]:
    g: dict[str, list[Evidence]] = defaultdict(list)
    for e in evidence:
        g[e.project or e.item_id].append(e)
    return dict(g)
