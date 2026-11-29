"""V6 contextual retrieval: search chunks that carry a prepended situating line (see chunkers.context_line)."""
from rag.variants.base import INDEX, RunState, component


@component("contextual", INDEX)
def contextual(st: RunState) -> None:
    st.chunkset = "ctx"
    if not st.queries:
        st.queries = [(st.job_text, None)]
