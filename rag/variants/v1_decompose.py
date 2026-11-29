"""V1 requirement decomposition: one retrieval per extracted requirement, merged with RRF."""
from rag.variants.base import QUERY, RunState, component, requirements_from_text


@component("decompose", QUERY)
def decompose(st: RunState) -> None:
    reqs = st.requirements or requirements_from_text(st.job_text)
    st.queries = [(r, r) for r in reqs] or [(st.job_text, None)]
