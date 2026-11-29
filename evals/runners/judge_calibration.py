"""LLM-judge calibration (B4): Cohen's kappa between the judge and YOUR labels on 30 proposals.

1) python -m evals.runners.judge_calibration sample   # writes evals/datasets/judge_items.jsonl (30 drafts)
2) python -m evals.runners.judge_calibration label    # you score each 1-5 in the terminal (stored as human_score)
3) python -m evals.runners.judge_calibration score    # judge scores them; writes evals/results/judge_calibration.json

No labels are invented: step 3 refuses to report kappa until all 30 items carry a human score.
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path

from agent import llm
from evals.metrics import cohen_kappa

ITEMS = Path("evals/datasets/judge_items.jsonl")
OUT = Path("evals/results/judge_calibration.json")


def heuristic_judge(job: str, proposal: str) -> int:
    """Deterministic stand-in used by the `fake` profile; real runs use agent/prompts/judge.md."""
    s = 3
    s += proposal.count("[E") >= 2
    s -= bool(re.match(r"(?i)(dear|hello|hi)\b", proposal.strip()))
    s += len(set(re.findall(r"[a-z]{4,}", job.lower())) & set(re.findall(r"[a-z]{4,}", proposal.lower()))) > 12
    s -= len(proposal.split()) > 260 or len(proposal.split()) < 50
    return max(1, min(5, s))


async def judge(job: str, proposal: str) -> int:
    out, _ = await llm.call("judge", "judge", {"job": job, "proposal": proposal},
                            baseline=lambda: str(heuristic_judge(job, proposal)))
    m = re.search(r"[1-5]", str(out))
    return int(m.group(0)) if m else 3


def sample() -> None:
    import evals.runners.harness as h
    h.isolate()
    from evals.runners.rag_eval import load_dev

    async def go():
        rows = []
        for persona in ("ai_ml_engineer", "fullstack_web", "data_analyst"):
            async with h.environment(persona) as env:
                for job in [r for r in load_dev(persona) if not r["gold"]["is_scam"]][:10]:
                    res = await h.run_job(env, job, force=True)
                    d = (res["values"].get("draft") or {}).get("cover_letter")
                    if d:
                        rows.append({"id": job["id"], "job": f"{job['title']}\n{job['description']}", "proposal": d,
                                     "human_score": None})
        ITEMS.write_text("".join(json.dumps(r) + "\n" for r in rows[:30]))
        print(f"wrote {len(rows[:30])} items to {ITEMS}; now run `label`")
    asyncio.run(go())


def label() -> None:
    rows = [json.loads(x) for x in ITEMS.read_text().splitlines()]
    for r in rows:
        if r["human_score"]:
            continue
        print("\n" + "=" * 80 + f"\nJOB: {r['job'][:600]}\n\nPROPOSAL:\n{r['proposal']}\n")
        while True:
            v = input("Your score 1-5 (q to stop): ").strip()
            if v == "q":
                break
            if v in {"1", "2", "3", "4", "5"}:
                r["human_score"] = int(v)
                break
        if v == "q":
            break
        ITEMS.write_text("".join(json.dumps(x) + "\n" for x in rows))
    ITEMS.write_text("".join(json.dumps(x) + "\n" for x in rows))


def score() -> None:
    rows = [json.loads(x) for x in ITEMS.read_text().splitlines()]
    missing = sum(r["human_score"] is None for r in rows)
    if missing:
        sys.exit(f"{missing} of {len(rows)} items have no human score yet; run `label` first")
    js = asyncio.run(asyncio.gather(*(judge(r["job"], r["proposal"]) for r in rows)))
    hs = [r["human_score"] for r in rows]
    coarse = lambda x: "low" if x <= 2 else "mid" if x == 3 else "high"  # noqa: E731
    res = {"n": len(rows), "kappa_5pt": round(cohen_kappa(hs, list(js)), 4),
           "kappa_3band": round(cohen_kappa([coarse(x) for x in hs], [coarse(x) for x in js]), 4),
           "disagreements": [{"id": r["id"], "human": h, "judge": j} for r, h, j in zip(rows, hs, js) if abs(h - j) >= 2]}
    OUT.write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    {"sample": sample, "label": label, "score": score}[sys.argv[1] if len(sys.argv) > 1 else "score"]()
