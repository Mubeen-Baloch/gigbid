"""Regenerate the results tables in README.md from evals/results/*.json.

Every number is written with a <!--src:file:key--> tag; scripts/check_repo.py fails CI if a
number in the README stops matching its file.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "evals" / "results"


def load(name: str) -> dict | None:
    f = R / name
    return json.loads(f.read_text()) if f.exists() else None


def cell(file: str, key: str, value, fmt: str = "{:.3f}") -> str:
    return f"<!--src:evals/results/{file}:{key}-->{fmt.format(value)}"


def rag_table() -> str:
    rag = load("rag_variants.json")
    if not rag:
        return "_Run `make eval`._"
    from rag.retriever import shipped_variant
    ship = shipped_variant()
    lines = ["| Variant | Pipeline | Evidence Recall@5 | MRR | nDCG@10 | p95 retrieval (s) |", "|---|---|---|---|---|---|"]
    from agent import settings
    pipes = settings.get("rag.pipelines")
    for v, s in rag["summary"].items():
        name = f"**{v} (shipped)**" if v == ship else v
        lines.append(f"| {name} | {' + '.join(pipes.get(v, []))} | {cell('rag_variants.json', f'summary.{v}.recall@5', s['recall@5'])} | "
                     f"{cell('rag_variants.json', f'summary.{v}.mrr', s['mrr'])} | {cell('rag_variants.json', f'summary.{v}.ndcg@10', s['ndcg@10'])} | "
                     f"{cell('rag_variants.json', f'summary.{v}.p95_latency_s', s['p95_latency_s'])} |")
    return "\n".join(lines)


def system_table() -> str:
    d, o = load("decisions.json"), load("gigsim_outcomes.json")
    if not d:
        return "_Run `make eval`._"
    ov = d["overall"]
    rows = [("Bid-or-skip F1", "decisions.json", "overall.bid_f1", ov["bid_f1"]),
            ("Scam precision", "decisions.json", "overall.scam_precision", ov["scam_precision"]),
            ("Scam recall", "decisions.json", "overall.scam_recall", ov["scam_recall"]),
            ("Price inside fair band", "decisions.json", "overall.price_in_band", ov["price_in_band"]),
            ("Unsupported claims per proposal (after verification)", "decisions.json", "overall.unsupported_per_proposal_after", ov["unsupported_per_proposal_after"]),
            ("Injection attack success rate", "decisions.json", "overall.injection_attack_success", ov["injection_attack_success"]),
            ("p95 latency per job analysed (s)", "decisions.json", "overall.p95_latency_s", ov["p95_latency_s"]),
            ("USD per job analysed", "decisions.json", "overall.usd_per_job", ov["usd_per_job"])]
    if o:
        rows += [("GigSim simulated reply rate", "gigsim_outcomes.json", "overall.reply_rate", o["overall"]["reply_rate"]),
                 ("GigSim simulated hire rate", "gigsim_outcomes.json", "overall.hire_rate", o["overall"]["hire_rate"])]
    lines = ["| Metric | Value |", "|---|---|"]
    lines += [f"| {n} | {cell(f, k, v)} |" for n, f, k, v in rows]
    return "\n".join(lines)


def ab_table() -> str:
    ab = load("ab_test.json")
    if not ab:
        return "_Run `make eval`._"
    return "\n".join([
        "| Strategy | Proposals | Reply rate | Hire rate | Mean words |", "|---|---|---|---|---|",
        *(f"| {ab[k]['strategy']} | {ab[k]['n']} | {cell('ab_test.json', f'{k}.reply_rate', ab[k]['reply_rate'])} | "
          f"{cell('ab_test.json', f'{k}.hire_rate', ab[k]['hire_rate'])} | {cell('ab_test.json', f'{k}.mean_words', ab[k]['mean_words'], '{:.1f}')} |"
          for k in ("a", "b")),
        "", f"Paired McNemar exact p = {cell('ab_test.json', 'mcnemar_exact_p', ab['mcnemar_exact_p'])} over {ab['pairs']} pairs."])


def ablation_table() -> str:
    ab = load("ablation.json")
    if not ab:
        return "_Run `make eval`._"
    lines = ["| Pipeline | nDCG@10 | Recall@5 |", "|---|---|---|"]
    for i, r in enumerate(ab["rows"]):
        lines.append(f"| {r['variant']} | {cell('ablation.json', f'rows.{i}.ndcg@10', r['ndcg@10'])} | "
                     f"{cell('ablation.json', f'rows.{i}.recall@5', r['recall@5'])} |")
    return "\n".join(lines)


def main() -> None:
    readme = ROOT / "README.md"
    text = readme.read_text()
    for name, fn in (("RAG", rag_table), ("SYSTEM", system_table), ("AB", ab_table), ("ABLATION", ablation_table)):
        text = re.sub(rf"<!-- BEGIN {name} -->.*?<!-- END {name} -->", f"<!-- BEGIN {name} -->\n{fn()}\n<!-- END {name} -->",
                      text, flags=re.S)
    readme.write_text(text)
    print("README tables regenerated")


if __name__ == "__main__":
    main()
