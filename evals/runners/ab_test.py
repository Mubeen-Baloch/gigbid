"""Extension X2: proposal strategy A/B test in GigSim with a significance test on reply rate.

Both strategies write a proposal for the SAME fixed jobs (paired design), so the comparison
controls for job and client. Reported: reply rates, two-proportion z-test, and an exact
McNemar test on the discordant pairs (the right test for paired binary outcomes).

    python -m evals.runners.ab_test --a evidence_first --b short --per-persona 20
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
from pathlib import Path

from evals.runners.harness import isolate

isolate()

from evals.runners.gigsim_outcomes import rates, run  # noqa: E402
from evals.runners.rag_eval import PERSONAS  # noqa: E402


def two_proportion_z(x1: int, n1: int, x2: int, n2: int) -> tuple[float, float]:
    p = (x1 + x2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2)) if 0 < p < 1 else 0
    z = ((x1 / n1) - (x2 / n2)) / se if se else 0.0
    pval = math.erfc(abs(z) / math.sqrt(2))
    return round(z, 4), round(pval, 6)


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact binomial test on discordant pairs b (A only) and c (B only)."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return round(min(1.0, 2 * tail), 6)


async def main_async(a):
    A, B = [], []
    for p in a.personas.split(","):
        A += await run(p, a.per_persona, a.a, f":ab-{a.a}")
        B += await run(p, a.per_persona, a.b, f":ab-{a.b}")
    by_job_b = {r["job_id"]: r for r in B}
    pairs = [(r, by_job_b[r["job_id"]]) for r in A if r.get("proposal_id") and by_job_b.get(r["job_id"], {}).get("proposal_id")]
    b = sum(x["replied"] and not y["replied"] for x, y in pairs)
    c = sum(y["replied"] and not x["replied"] for x, y in pairs)
    ra, rb = rates(A), rates(B)
    z, pz = two_proportion_z(round(ra["reply_rate"] * ra["n"]), ra["n"], round(rb["reply_rate"] * rb["n"]), rb["n"])
    return {"design": "paired, same jobs", "a": {"strategy": a.a, **ra}, "b": {"strategy": a.b, **rb},
            "pairs": len(pairs), "discordant": {"a_only": b, "b_only": c},
            "two_proportion_z": z, "two_proportion_p": pz, "mcnemar_exact_p": mcnemar_exact(b, c),
            "significant_at_0.05": mcnemar_exact(b, c) < 0.05, "rows": {"a": A, "b": B}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", default="evidence_first")
    ap.add_argument("--b", default="short")
    ap.add_argument("--personas", default=",".join(PERSONAS))
    ap.add_argument("--per-persona", type=int, default=20)
    ap.add_argument("--out", default="evals/results/ab_test.json")
    a = ap.parse_args()
    res = asyncio.run(main_async(a))
    Path(a.out).write_text(json.dumps(res, indent=2))
    print(json.dumps({k: v for k, v in res.items() if k != "rows"}, indent=2))


if __name__ == "__main__":
    main()
