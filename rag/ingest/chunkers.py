"""Chunkers. `fixed` is the V0 baseline; `structured` respects headings and code boundaries."""
from __future__ import annotations

import re

from rag.models import Chunk, Item


def _meta(item: Item) -> dict:
    return {"persona": item.persona, "type": item.type, "project": item.project, "skills": item.skills,
            "date": item.date, "client_industry": item.client_industry, "outcome": item.outcome,
            "source": item.source, "title": item.title}


def fixed(item: Item, size: int = 400, overlap: int = 50) -> list[Chunk]:
    t = item.text
    out, i, n = [], 0, 0
    while i < len(t):
        piece = t[i:i + size]
        out.append(Chunk(id=f"{item.id}#{n}", item_id=item.id, text=piece, raw=piece, meta=_meta(item)))
        i += size - overlap
        n += 1
    return out or [Chunk(id=f"{item.id}#0", item_id=item.id, text=t, raw=t, meta=_meta(item))]


def structured(item: Item, max_chars: int = 900) -> list[Chunk]:
    """Split on markdown headings (prose) or top-level defs (code); short items stay whole."""
    t = item.text.strip()
    if len(t) <= max_chars or item.type in {"proposal", "review"}:
        parts = [t]
    elif item.type == "code":
        parts = re.split(r"\n(?=# file: |def |class |export )", t)
    else:
        parts = re.split(r"\n(?=#{1,3} )", t)
    merged: list[str] = []
    for p in parts:
        if merged and len(merged[-1]) + len(p) < max_chars // 2:
            merged[-1] += "\n" + p
        else:
            merged.append(p)
    return [Chunk(id=f"{item.id}#{n}", item_id=item.id, text=p, raw=p, meta=_meta(item))
            for n, p in enumerate(merged) if p.strip()]


def context_line(item: Item) -> str:
    """V6 contextual retrieval: a situating line prepended to each chunk before indexing.

    Generated deterministically from metadata here; `contextual_llm` in v6 can replace it
    with a model-written line when an LLM is available.
    """
    kind = {"case_study": "Case study", "readme": "Repository README", "code": "Source code",
            "proposal": "Past proposal", "review": "Client review", "cv": "CV", "upload": "Portfolio item"}[item.type]
    bits = [f"{kind}: {item.title}" if item.title else kind]
    if item.client_industry:
        bits.append(f"client industry {item.client_industry}")
    if item.skills:
        bits.append("skills " + ", ".join(item.skills))
    if item.outcome:
        bits.append(f"outcome {item.outcome}")
    return "[" + "; ".join(bits) + "]"
