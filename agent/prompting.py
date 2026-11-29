"""Load versioned prompts from agent/prompts/*.md (no inline prompts anywhere else)."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

import yaml

DIR = Path(__file__).parent / "prompts"
_VAR = re.compile(r"\{\{(\w+)\}\}")


@lru_cache(maxsize=64)
def load(name: str) -> dict:
    raw = (DIR / f"{name}.md").read_text()
    _, fm, body = raw.split("---", 2)
    meta = yaml.safe_load(fm)
    parts = re.split(r"^# (system|user)\s*$", body, flags=re.M)
    sections = {parts[i]: parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}
    return {"meta": meta, "system": sections.get("system", ""), "user": sections.get("user", "")}


def _s(v) -> str:
    if isinstance(v, str):
        return v
    if hasattr(v, "model_dump"):
        v = v.model_dump()
    return json.dumps(v, ensure_ascii=False, default=str)


def render(name: str, **vars) -> tuple[str, str, str]:
    """Returns (system, user, version). Missing variables render empty."""
    p = load(name)
    fill = lambda t: _VAR.sub(lambda m: _s(vars.get(m.group(1), "")), t)  # noqa: E731
    return fill(p["system"]), fill(p["user"]), f"{name}@{p['meta']['version']}"
