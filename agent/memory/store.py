"""Long-term memory on a LangGraph store (Postgres in production, in-memory in tests).

Namespaces
  ("edits", user)     staging: each approved edit's diff and detected patterns (bounded)
  ("style", user)     PROMOTED style rules            <- promotion_rules.promote_style
  ("outcome", user)   PROMOTED per-category outcomes  <- promotion_rules.promote_outcomes
Users can list and delete promoted items from Settings -> Memory.
"""
from __future__ import annotations

import os
import time
import uuid

from langgraph.store.base import BaseStore

from agent.memory import promotion_rules as rules

MAX_EDITS = 50


async def record_edit(store: BaseStore, user: str, before: str, after: str, job_id: str) -> dict:
    pats = rules.edit_patterns(before, after)
    eid = f"{int(time.time() * 1000)}-{uuid.uuid4().hex[:6]}"
    await store.aput(("edits", user), eid, {"job_id": job_id, "patterns": pats, "diff": rules.diff(before, after)[:4000],
                                           "ts": time.time()})
    edits = sorted(await store.asearch(("edits", user), limit=MAX_EDITS), key=lambda i: i.key)
    for old in edits[:-MAX_EDITS]:
        await store.adelete(("edits", user), old.key)
    promoted = rules.promote_style([e.value for e in edits])
    existing = {i.key for i in await store.asearch(("style", user), limit=100)}
    deleted = {i.key for i in await store.asearch(("style_deleted", user), limit=200)}
    newly = []
    for p in promoted:
        if p["id"] in deleted:
            continue  # the user deleted this rule; do not re-learn it silently
        await store.aput(("style", user), p["id"], {**p, "promoted_at": time.time()})
        if p["id"] not in existing:
            newly.append(p)
    return {"patterns": pats, "promoted": newly}


async def style_rules(store: BaseStore | None, user: str) -> list[dict]:
    if store is None:
        return []
    return [i.value for i in await store.asearch(("style", user), limit=50)]


async def delete_style_rule(store: BaseStore, user: str, rule_id: str) -> None:
    await store.adelete(("style", user), rule_id)
    await store.aput(("style_deleted", user), rule_id, {"ts": time.time()})


async def save_outcomes(store: BaseStore, user: str, records: list[dict]) -> dict[str, dict]:
    promoted = rules.promote_outcomes(records)
    for cat, v in promoted.items():
        await store.aput(("outcome", user), cat, {**v, "promoted_at": time.time()})
    return promoted


async def outcome_hints(store: BaseStore | None, user: str, category: str | None) -> dict | None:
    if store is None or not category:
        return None
    item = await store.aget(("outcome", user), category)
    return item.value if item else None


async def list_memory(store: BaseStore, user: str) -> dict:
    return {"style": [{"key": i.key, **i.value} for i in await store.asearch(("style", user), limit=100)],
            "outcome": [{"key": i.key, **i.value} for i in await store.asearch(("outcome", user), limit=100)]}


async def delete_memory(store: BaseStore, user: str, kind: str, key: str) -> None:
    if kind == "style":
        await delete_style_rule(store, user, key)
    else:
        await store.adelete(("outcome", user), key)


def store_url() -> str | None:
    url = os.getenv("CHECKPOINT_URL") or os.getenv("DATABASE_URL", "")
    return url if url.startswith("postgres") else None
