"""File-backed per-tenant portfolio: the source of truth the Portfolio MCP server indexes.

Layout: data/processed/portfolio/<tenant>/{tenant.json, items.jsonl}
- tenant.json: {"persona": "ai_ml_engineer" | null, "deleted": [...]}
- items.jsonl: items the user uploaded in the UI

The API writes here; the Portfolio server calls `sync(tenant)` before each query, which
re-indexes only what changed (incremental re-indexing, B1).
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from rag.index.store import PortfolioIndex, get_index
from rag.ingest.loaders import load_persona
from rag.models import Item

BASE = Path(os.getenv("PORTFOLIO_STORE", Path(__file__).resolve().parents[2] / "data" / "processed" / "portfolio"))
_seen: dict[str, dict[str, str]] = {}
_mtimes: dict[str, tuple[float, float]] = {}


def _dir(tenant: str) -> Path:
    safe = "".join(ch for ch in tenant if ch.isalnum() or ch in "-_")
    d = BASE / safe
    d.mkdir(parents=True, exist_ok=True)
    return d


def tenant_config(tenant: str) -> dict:
    f = _dir(tenant) / "tenant.json"
    return json.loads(f.read_text()) if f.exists() else {"persona": None, "deleted": []}


def set_persona(tenant: str, persona: str | None) -> None:
    cfg = tenant_config(tenant)
    cfg["persona"] = persona
    (_dir(tenant) / "tenant.json").write_text(json.dumps(cfg))


def add_item(tenant: str, item: Item) -> None:
    with open(_dir(tenant) / "items.jsonl", "a") as f:
        f.write(item.model_dump_json() + "\n")


def delete_item(tenant: str, item_id: str) -> None:
    cfg = tenant_config(tenant)
    cfg.setdefault("deleted", []).append(item_id)
    (_dir(tenant) / "tenant.json").write_text(json.dumps(cfg))


def all_items(tenant: str) -> list[Item]:
    cfg = tenant_config(tenant)
    items: dict[str, Item] = {}
    if cfg.get("persona"):
        items.update({i.id: i for i in load_persona(cfg["persona"])})
    f = _dir(tenant) / "items.jsonl"
    if f.exists():
        for line in f.read_text().splitlines():
            if line.strip():
                it = Item.model_validate_json(line)
                items[it.id] = it
    for d in cfg.get("deleted", []):
        items.pop(d, None)
    return list(items.values())


def sync(tenant: str) -> PortfolioIndex:
    d = _dir(tenant)
    mt = tuple((d / n).stat().st_mtime if (d / n).exists() else 0.0 for n in ("tenant.json", "items.jsonl"))
    idx = get_index(tenant)
    if _mtimes.get(tenant) == mt and idx.items:
        return idx
    current = {i.id: i for i in all_items(tenant)}
    digests = {k: hashlib.sha1(v.model_dump_json().encode()).hexdigest() for k, v in current.items()}
    prev = _seen.get(tenant, {})
    changed = [current[k] for k, h in digests.items() if prev.get(k) != h]
    removed = [k for k in prev if k not in current]
    if removed:
        idx.remove(removed)
    if changed:
        idx.add(changed)
    _seen[tenant] = digests
    _mtimes[tenant] = mt
    return idx
