"""V3 cross-encoder reranking of each query's candidates (precision at small k)."""
from rag.index.embed import reranker
from rag.variants.base import POST, RunState, component


@component("rerank", POST)
def rerank(st: RunState) -> None:
    rr = reranker()
    for qi, cands in st.per_query.items():
        top = cands[: max(20, st.k * 3)]
        if not top:
            continue
        q = st.queries[qi][0]
        scores = rr.score(q, [c.chunk.raw for c in top])
        for c, s in zip(top, scores):
            c.score = s
        st.per_query[qi] = sorted(top, key=lambda c: -c.score)
