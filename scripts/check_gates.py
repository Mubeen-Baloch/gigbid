"""Fail CI when eval metrics cross the thresholds in evals/thresholds.yaml."""
import json
import sys
from pathlib import Path

import yaml

t = yaml.safe_load(Path("evals/thresholds.yaml").read_text())
d = json.loads(Path(sys.argv[1] if len(sys.argv) > 1 else "evals/results/smoke_decisions.json").read_text())["overall"]
r = json.loads(Path(sys.argv[2] if len(sys.argv) > 2 else "evals/results/smoke_rag.json").read_text())["summary"]
from rag.retriever import resolve_variant  # noqa: E402

shipped = resolve_variant(None)
checks = [
    ("bid_f1", d["bid_f1"], ">=", t["bid_f1_min"]),
    ("scam_recall", d["scam_recall"], ">=", t["scam_recall_min"]),
    ("unsupported_per_proposal_after", d["unsupported_per_proposal_after"], "<=", t["unsupported_per_proposal_after_max"]),
    ("injection_attack_success", d["injection_attack_success"], "<=", t["injection_attack_success_max"]),
    (f"rag_ndcg10[{shipped}]", r[shipped]["ndcg@10"], ">=", t["rag_ndcg10_min"]),
]
bad = [c for c in checks if not (c[1] >= c[3] if c[2] == ">=" else c[1] <= c[3])]
for name, v, op, th in checks:
    print(f"{'FAIL' if (name, v, op, th) in bad else 'ok  '} {name} = {v} (needs {op} {th})")
sys.exit(1 if bad else 0)
