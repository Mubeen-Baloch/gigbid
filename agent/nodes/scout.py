"""Scout: run saved searches, de-duplicate, queue new jobs. Called by the worker on a schedule."""
from __future__ import annotations

import hashlib
import re

from agent import trace
from agent.marketplace_port import MarketplacePort


def content_hash(job: dict) -> str:
    """Reposts get new ids; the normalised title+description identifies them."""
    text = re.sub(r"\W+", " ", f"{job.get('title', '')} {job.get('description', '')}".lower()).strip()
    return hashlib.sha256(text.encode()).hexdigest()[:20]


async def scout(port: MarketplacePort, searches: list[dict], seen_ids: set[str], seen_hashes: set[str],
                since: str | None = None, max_jobs: int = 25) -> tuple[list[dict], list[dict]]:
    """Returns (new_jobs, duplicates). `seen_*` come from the jobs table (idempotent across restarts)."""
    new, dups = [], []
    for s in searches:
        jobs = await port.search_jobs("scout", query=s.get("query", ""), skills=s.get("skills", []),
                                      category=s.get("category"), since=since, limit=min(50, max_jobs))
        for j in jobs:
            h = content_hash(j)
            if j["id"] in seen_ids:
                continue
            if h in seen_hashes:
                dups.append({**j, "_content_hash": h})
                seen_ids.add(j["id"])
                continue
            seen_ids.add(j["id"])
            seen_hashes.add(h)
            new.append({**j, "_content_hash": h})
            if len(new) >= max_jobs:
                break
    trace.emit("scout", searches=len(searches), new=len(new), duplicates=len(dups))
    return new, dups
