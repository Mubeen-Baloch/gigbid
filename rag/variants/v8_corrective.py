"""V8 corrective RAG: grade each requirement's evidence, re-query once when weak, and mark
the requirement as unsupported (`no_evidence`) when it is still weak, so the writer refuses
to claim it. The agentic loop version lives in the bid graph (matcher -> regrade); this
component is the same logic usable inside the retrieval pipeline for evals."""
from rag.index.embed import reranker
from rag.variants.base import POST, RunState, component


def grade(q: str, text: str) -> float:
    s = reranker().score(q, [text])[0]
    return float(s)


@component("corrective", POST)
def corrective(st: RunState) -> None:
    from rag.variants.v2_hybrid import run_hybrid
    cfg = st.cfg.get("corrective", {"min_score": 0.25, "max_requery": 1})
    weak: list[str] = []
    for qi, cands in list(st.per_query.items()):
        q, req = st.queries[qi]
        best = max((grade(q, c.chunk.raw) for c in cands[:3]), default=0.0)
        tries = 0
        while best < cfg["min_score"] and tries < cfg["max_requery"]:
            tries += 1
            expanded = f"{q} project experience built using {q}"
            cands = run_hybrid(st, qi, expanded, req)
            best = max((grade(q, c.chunk.raw) for c in cands[:3]), default=0.0)
            st.per_query[qi] = cands
        if best < cfg["min_score"]:
            weak.append(req or q)
            st.per_query[qi] = []
    st.notes["no_evidence"] = weak
