"""Retrieval eval: Recall@5, MRR, nDCG@10 per variant and persona against gold evidence.

    python -m evals.runners.rag_eval [--variants v0,v2,best] [--limit 50] [--out evals/results/rag_variants.json]
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from agent import settings
from evals.metrics import mrr, ndcg_at_k, percentile, recall_at_k
from rag.index.store import index_persona
from rag.retriever import run

ROOT = Path(__file__).resolve().parents[2]
PERSONAS = ["ai_ml_engineer", "fullstack_web", "data_analyst"]


def load_dev(persona: str, limit: int | None = None) -> list[dict]:
    rows = [json.loads(l) for l in (ROOT / "evals" / "datasets" / f"dev_{persona}.jsonl").read_text().splitlines()]
    return rows[:limit] if limit else rows


def job_text(j: dict) -> str:
    return f"{j['title']}\n{j['description']}"


def evaluate(variant: str, persona: str, limit: int | None = None) -> dict:
    idx = index_persona(f"eval-{persona}", persona)
    rows = [r for r in load_dev(persona, limit) if r["gold"]["relevant_evidence"]]
    r5, m, n10, lat, by_nreq = [], [], [], [], {"<4": [], ">=4": []}
    for r in rows:
        t0 = time.perf_counter()
        res = run(idx, job_text(r), r["skills"], variant=variant, k=10)
        lat.append(time.perf_counter() - t0)
        ranked = [e.item_id for e in res.evidence]
        gold = set(r["gold"]["relevant_evidence"])
        rec = recall_at_k(ranked, gold, 5)
        r5.append(rec)
        m.append(mrr(ranked, gold))
        n10.append(ndcg_at_k(ranked, gold, 10))
        by_nreq[">=4" if len(r["skills"]) >= 4 else "<4"].append(rec)
    avg = lambda xs: round(sum(xs) / len(xs), 4) if xs else None  # noqa: E731
    return {"variant": variant, "persona": persona, "n": len(rows), "recall@5": avg(r5), "mrr": avg(m),
            "ndcg@10": avg(n10), "p50_latency_s": round(percentile(lat, 0.5), 4),
            "p95_latency_s": round(percentile(lat, 0.95), 4),
            "recall@5_by_requirements": {k: avg(v) for k, v in by_nreq.items()}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", default=",".join(settings.get("rag.pipelines")))
    ap.add_argument("--personas", default=",".join(PERSONAS))
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--out", default="evals/results/rag_variants.json")
    a = ap.parse_args()
    rows = [evaluate(v, p, a.limit) for v in a.variants.split(",") for p in a.personas.split(",")]
    summary = {}
    for v in a.variants.split(","):
        vs = [r for r in rows if r["variant"] == v]
        summary[v] = {k: round(sum(r[k] for r in vs) / len(vs), 4) for k in ("recall@5", "mrr", "ndcg@10", "p95_latency_s")}
    out = {"config": {"embeddings": settings.get("embeddings"), "reranker": settings.get("reranker")},
           "rows": rows, "summary": summary}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, indent=2))
    for v, s in summary.items():
        print(f"{v:6s} R@5={s['recall@5']:.3f} MRR={s['mrr']:.3f} nDCG@10={s['ndcg@10']:.3f} p95={s['p95_latency_s']:.3f}s")


if __name__ == "__main__":
    main()
