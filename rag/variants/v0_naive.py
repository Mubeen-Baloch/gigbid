"""V0 baseline: fixed 400-char chunks, top-k cosine on the whole job post."""
from rag.variants.base import INDEX, QUERY, Cand, RunState, component


@component("naive", QUERY)
def naive(st: RunState) -> None:
    st.queries = [(st.job_text, None)]
    st.chunkset = "naive"
    st.retriever = "dense"


@component("dense", INDEX)
def dense(st: RunState) -> None:
    st.retriever = "dense"


def run_dense(st: RunState, qi: int, q: str, req: str | None) -> list[Cand]:
    return [Cand(c, s, req) for c, s in st.index.dense(q, k=max(20, st.k * 3), cs=st.chunkset)]
