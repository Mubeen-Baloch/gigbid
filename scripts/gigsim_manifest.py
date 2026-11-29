"""Regenerate gigsim/MANIFEST.sha256 (only when the simulator itself is intentionally updated)."""
import hashlib
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
files = [f for f in subprocess.run(["git", "ls-files", "gigsim"], cwd=root, capture_output=True, text=True).stdout.split()
         if f != "gigsim/MANIFEST.sha256"]
(root / "gigsim" / "MANIFEST.sha256").write_text(
    "".join(f"{hashlib.sha256((root / f).read_bytes()).hexdigest()}  {f}\n" for f in sorted(files)))
print(f"{len(files)} files")
