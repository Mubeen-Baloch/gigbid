"""Ablation of the shipped RAG pipeline: drop one component at a time (R&D question B).

    python -m evals.runners.ablation [--base best] [--limit 60]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from agent import settings
from evals.runners.rag_eval import PERSONAS, evaluate


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=None, help="pipeline to ablate (default: the shipped variant)")
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--out", default="evals/results/ablation.json")
    a = ap.parse_args()
    from rag.retriever import resolve_variant
    a.base = a.base or resolve_variant(None)
    pipes = settings.config()["rag"]["pipelines"]
    base = pipes[a.base]
    variants = {a.base: base}
    for comp in base:
        rest = [c for c in base if c != comp]
        if not rest or rest == ["decompose"]:
            rest = rest + ["dense"]
        variants[f"-{comp}"] = rest
    rows = []
    for name, comps in variants.items():
        pipes[f"abl{name}"] = comps
        per = [evaluate(f"abl{name}", p, a.limit) for p in PERSONAS]
        rows.append({"variant": name, "components": comps,
                     **{k: round(sum(r[k] for r in per) / len(per), 4) for k in ("recall@5", "mrr", "ndcg@10")},
                     "by_persona": {r["persona"]: r["ndcg@10"] for r in per}})
        print(f"{name:16s} {comps} nDCG@10={rows[-1]['ndcg@10']:.3f}")
    Path(a.out).write_text(json.dumps({"base": a.base, "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
