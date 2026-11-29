"""V2 hybrid: BM25 plus dense, fused with reciprocal rank fusion.

Exact tool names ("Celery", "dbt", "Pinecone") are where BM25 beats embeddings.
"""
from rag.variants.base import RETRIEVE, Cand, RunState, component, rrf


@component("hybrid", RETRIEVE)
def hybrid(st: RunState) -> None:
    st.retriever = "hybrid"


def run_hybrid(st: RunState, qi: int, q: str, req: str | None) -> list[Cand]:
    n = max(20, st.k * 3)
    d = st.index.dense(q, k=n, cs=st.chunkset)
    b = st.index.bm25(q, k=n, cs=st.chunkset)
    by_id = {c.id: c for c, _ in d + b}
    fused = rrf([[(c.id, s) for c, s in d], [(c.id, s) for c, s in b]], k=st.cfg.get("rrf_k", 60))
    return [Cand(by_id[i], s, req) for i, s in sorted(fused.items(), key=lambda x: -x[1])]
