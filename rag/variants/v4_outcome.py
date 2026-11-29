"""V4 outcome-aware ranking: boost evidence from projects whose proposals won or got replies."""
from collections import defaultdict

from rag.variants.base import POST, RunState, component


def project_outcomes(st: RunState) -> dict[str, float]:
    weights = st.cfg.get("outcome_boost", {"won": 0.15, "replied": 0.07, "ignored": -0.05})
    agg: dict[str, list[float]] = defaultdict(list)
    for it in st.index.items.values():
        if it.type == "proposal" and it.project and it.outcome:
            agg[it.project].append(weights.get(it.outcome, 0.0))
    return {p: sum(v) / len(v) for p, v in agg.items()}


@component("outcome_boost", POST)
def outcome_boost(st: RunState) -> None:
    boost = project_outcomes(st)
    weights = st.cfg.get("outcome_boost", {})
    for qi, cands in st.per_query.items():
        if not cands:
            continue
        scale = max(abs(c.score) for c in cands) or 1.0
        for c in cands:
            b = boost.get(c.chunk.meta.get("project") or "", 0.0)
            if c.chunk.meta.get("type") == "proposal":
                b += weights.get(c.chunk.meta.get("outcome") or "", 0.0)
            c.score += b * scale
        st.per_query[qi] = sorted(cands, key=lambda c: -c.score)
