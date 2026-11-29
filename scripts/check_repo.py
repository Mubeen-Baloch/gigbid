"""Repository rules CI enforces:
1. no secrets committed;  2. nothing under gigsim/ changed (checksum manifest);
3. every prompt lives in agent/prompts/;  4. every number in README.md traces to evals/results/.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
errors: list[str] = []
files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()

# 1. secrets
SECRET = re.compile(r"(gsk_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|"
                    r"-----BEGIN (?:RSA |EC )?PRIVATE KEY-----|xox[bp]-[A-Za-z0-9-]{20,})")
for f in files:
    if f == ".env" or f.endswith("/.env"):
        errors.append(f"committed env file: {f}")
    p = ROOT / f
    if p.suffix in {".png", ".jpg", ".woff2", ".sqlite", ".lock"} or not p.is_file() or p.stat().st_size > 2_000_000:
        continue
    try:
        if SECRET.search(p.read_text(errors="ignore")):
            errors.append(f"possible secret in {f}")
    except OSError:
        pass

# 2. gigsim unchanged
manifest = ROOT / "gigsim" / "MANIFEST.sha256"
want = dict(line.split("  ", 1)[::-1] for line in manifest.read_text().splitlines() if line.strip())
for f in sorted(x for x in files if x.startswith("gigsim/") and x != "gigsim/MANIFEST.sha256"):
    h = hashlib.sha256((ROOT / f).read_bytes()).hexdigest()
    if want.get(f) != h:
        errors.append(f"gigsim/ changed: {f}")
for f in want:
    if f not in files:
        errors.append(f"gigsim/ file removed: {f}")

# 3. prompts only in agent/prompts (no system prompts or prompt templates inline)
INLINE = re.compile(r"(ChatPromptTemplate|SystemMessage\(|\(\"system\",\s*\"[^\"]{40,})")
for f in files:
    if f.endswith(".py") and f.startswith(("agent/", "apps/api/", "rag/", "worker/")) and INLINE.search((ROOT / f).read_text()):
        errors.append(f"inline prompt in {f}: move it to agent/prompts/*.md")
used = set(re.findall(r"llm\.call\(\s*\"\w+\",\s*\"(\w+)\"", "\n".join((ROOT / f).read_text() for f in files if f.endswith(".py"))))
for name in used:
    if not (ROOT / "agent" / "prompts" / f"{name}.md").exists():
        errors.append(f"prompt {name!r} used in code but agent/prompts/{name}.md is missing")

# 4. README numbers trace to results: <!--src:evals/results/x.json:a.b.c-->value
readme = (ROOT / "README.md").read_text()
for m in re.finditer(r"<!--src:([^:]+):([^>]+)-->\s*([-\d.]+)", readme):
    path, key, shown = m.groups()
    try:
        cur = json.loads((ROOT / path).read_text())
        for k in key.split("."):
            cur = cur[int(k)] if isinstance(cur, list) else cur[k]
        if abs(float(cur) - float(shown)) > 0.0006:
            errors.append(f"README shows {shown} for {path}:{key} but the file says {cur}")
    except (FileNotFoundError, KeyError, IndexError, ValueError) as e:
        errors.append(f"README cites {path}:{key} which does not resolve ({e})")
untagged = [n for n in re.findall(r"\|\s*(\d+\.\d{2,})\s*\|", re.sub(r"<!--src:[^>]+-->\s*[-\d.]+", "", readme))]
if untagged:
    errors.append(f"README table numbers without a results source: {untagged[:5]}")

for e in errors:
    print("ERROR", e)
print("repo checks:", "FAILED" if errors else "ok")
sys.exit(1 if errors else 0)
