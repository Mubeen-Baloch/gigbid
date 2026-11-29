"""V7 HyDE: retrieve with a hypothetical ideal proposal for the job instead of the raw post."""
from rag.variants.base import QUERY, RunState, component, requirements_from_text


def template_hypothesis(job_text: str, reqs: list[str]) -> str:
    return ("In a previous project I built a similar system using " + ", ".join(reqs or ["the requested stack"]) +
            ". I designed the architecture, shipped it to production and measured the results for the client.")


@component("hyde", QUERY)
def hyde(st: RunState) -> None:
    reqs = st.requirements or requirements_from_text(st.job_text)
    if st.generate:
        hyp = st.generate("hyde", {"job": st.job_text, "requirements": reqs})
    else:
        hyp = template_hypothesis(st.job_text, reqs)
    st.queries = [(hyp, None)]
    st.notes["hyde"] = hyp
