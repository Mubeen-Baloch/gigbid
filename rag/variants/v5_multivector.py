"""V5 multi-vector items: summary, README and code indexed separately, returned as one project.

A project matches if any of its views matches; all its views are then returned together,
so a repo whose README looks irrelevant still surfaces through its code.
"""
from collections import defaultdict

from rag.variants.base import RETRIEVE, Cand, RunState, component
from rag.variants.v2_hybrid import run_hybrid


@component("multivector", RETRIEVE)
def multivector(st: RunState) -> None:
    st.retriever = "multivector"
    if not st.queries:
        st.queries = [(st.job_text, None)]


def run_multivector(st: RunState, qi: int, q: str, req: str | None) -> list[Cand]:
    base = run_hybrid(st, qi, q, req)
    proj_score: dict[str, float] = defaultdict(float)
    for c in base:
        p = c.chunk.meta.get("project")
        if p:
            proj_score[p] = max(proj_score[p], c.score)
    out = list(base)
    seen = {c.chunk.item_id for c in base}
    first_chunk = {}
    for ch in st.index.chunks[st.chunkset]:
        first_chunk.setdefault(ch.item_id, ch)
    for item_id, ch in first_chunk.items():
        p = ch.meta.get("project")
        if p in proj_score and item_id not in seen and ch.meta.get("type") in {"case_study", "readme", "code"}:
            out.append(Cand(ch, proj_score[p] * 0.9, req))
    return sorted(out, key=lambda c: -c.score)
