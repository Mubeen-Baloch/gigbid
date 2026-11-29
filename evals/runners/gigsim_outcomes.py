"""GigSim outcome run: approve every drafted proposal on a fixed job set (eval only), advance the
simulator clock, and measure simulated reply and hire rates.

    python -m evals.runners.gigsim_outcomes --per-persona 15 [--strategy evidence_first]
"""
from __future__ import annotations

import argparse
import asyncio
import json
from datetime import timedelta
from pathlib import Path

from evals.runners.harness import isolate

isolate()

from evals.runners.harness import environment, run_job  # noqa: E402
from evals.runners.rag_eval import PERSONAS, load_dev  # noqa: E402


def fixed_jobs(persona: str, n: int) -> list[dict]:
    """The fixed set: the first n dev jobs gold-labelled 'bid' (same set every run)."""
    return [r for r in load_dev(persona) if r["gold"]["bid"]][:n]


async def run(persona: str, n: int, strategy: str, tag: str) -> list[dict]:
    out = []
    async with environment(persona) as env:
        # eval-only: give the simulated account enough Connects that strategy order cannot bias results
        env["world"].db.execute("UPDATE connects SET balance=100000 WHERE freelancer=?", (f"fl-{persona}",))
        for job in fixed_jobs(persona, n):
            deps_fn = env["deps"]

            def deps_with_strategy(fn=deps_fn):
                d = fn()
                d.profile["proposal_strategy"] = strategy
                return d
            env["deps"] = deps_with_strategy
            res = await run_job(env, job, force=True, approve=True, tag=tag)
            env["deps"] = deps_fn
            sub = res["values"].get("submission") or {}
            out.append({"job_id": job["id"], "proposal_id": sub.get("proposal_id"), "category": job["category"],
                        "words": len((res["values"].get("draft") or {}).get("cover_letter", "").split())})
        w = env["world"]
        w.offset += timedelta(hours=60)  # let every scheduled client decision come due
        who = f"fl-{persona}"
        w.due_events(who)
        for o in out:
            if not o["proposal_id"]:
                o["status"] = "not_submitted"
                continue
            row = w.db.execute("SELECT status, decision FROM proposals WHERE id=?", (o["proposal_id"],)).fetchone()
            d = json.loads(row[1] or "{}")
            o.update({"status": row[0], "replied": bool(d.get("replied")), "interview": bool(d.get("interview")),
                      "hired": bool(d.get("hired")), "client_score": d.get("score"),
                      "generic_opening": d.get("generic_opening"), "coverage": d.get("coverage")})
    return out


def rates(rows: list[dict]) -> dict:
    sub = [r for r in rows if r.get("proposal_id")]
    n = len(sub) or 1
    return {"n": len(sub), "reply_rate": round(sum(r["replied"] for r in sub) / n, 4),
            "interview_rate": round(sum(r["interview"] for r in sub) / n, 4),
            "hire_rate": round(sum(r["hired"] for r in sub) / n, 4),
            "mean_words": round(sum(r["words"] for r in sub) / n, 1)}


async def main_async(a):
    per = {}
    for p in a.personas.split(","):
        rows = await run(p, a.per_persona, a.strategy, f":{a.strategy}")
        per[p] = {**rates(rows), "rows": rows}
    allrows = [r for v in per.values() for r in v["rows"]]
    return {"strategy": a.strategy, "per_persona": a.per_persona, "overall": rates(allrows), "personas": per}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--personas", default=",".join(PERSONAS))
    ap.add_argument("--per-persona", type=int, default=15)
    ap.add_argument("--strategy", default="evidence_first")
    ap.add_argument("--out", default="evals/results/gigsim_outcomes.json")
    a = ap.parse_args()
    res = asyncio.run(main_async(a))
    Path(a.out).write_text(json.dumps(res, indent=2))
    print(json.dumps(res["overall"], indent=2))


if __name__ == "__main__":
    main()
