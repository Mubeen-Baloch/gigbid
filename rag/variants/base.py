"""Composable retrieval components. A variant is a list of component names (config.rag.pipelines).

Stages run in a fixed order: query -> index -> retrieve -> post. Each component sets or
transforms one part of the RunState, so `[decompose, hybrid, rerank]` composes V1+V2+V3.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from rag.index.store import PortfolioIndex
from rag.models import Chunk

QUERY, INDEX, RETRIEVE, POST = "query", "index", "retrieve", "post"
REGISTRY: dict[str, tuple[str, Callable[[RunState], None]]] = {}


def component(name: str, stage: str):
    def deco(fn):
        REGISTRY[name] = (stage, fn)
        return fn
    return deco


@dataclass
class Cand:
    chunk: Chunk
    score: float
    requirement: str | None = None


@dataclass
class RunState:
    index: PortfolioIndex
    job_text: str
    requirements: list[str]
    k: int
    cfg: dict[str, Any]
    generate: Callable[[str, dict], str] | None = None   # LLM hook for HyDE / contextual lines
    queries: list[tuple[str, str | None]] = field(default_factory=list)  # (query text, requirement)
    chunkset: str = "std"
    retriever: str = "dense"
    per_query: dict[int, list[Cand]] = field(default_factory=dict)
    notes: dict[str, Any] = field(default_factory=dict)


def rrf(lists: list[list[tuple[str, float]]], k: int = 60) -> dict[str, float]:
    out: dict[str, float] = {}
    for lst in lists:
        for rank, (key, _) in enumerate(lst):
            out[key] = out.get(key, 0.0) + 1.0 / (k + rank + 1)
    return out


def requirements_from_text(text: str) -> list[str]:
    """Fallback requirement extraction when no JobSpec is supplied (e.g. raw evals)."""
    reqs: list[str] = []
    m = re.search(r"(?i)requirements?:\s*(?:experience with\s*)?([^.]+)\.", text)
    if m:
        reqs += [r.strip() for r in re.split(r",| and ", m.group(1)) if r.strip()]
    m = re.search(r"(?i)nice to have:\s*([^.]+)\.", text)
    if m:
        reqs += [r.strip() for r in m.group(1).split(",") if r.strip()]
    m = re.search(r"(?i)deliverables?:\s*([^.]+)\.", text)
    if m:
        reqs += [r.strip() for r in re.split(r",| and ", m.group(1)) if r.strip()]
    seen, out = set(), []
    for r in reqs:
        if r.lower() not in seen:
            seen.add(r.lower())
            out.append(r)
    return out[:8]
