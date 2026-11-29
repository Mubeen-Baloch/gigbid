"""Portfolio tool implementations (pure functions; server.py registers them with MCP)."""
from __future__ import annotations

import os
from collections import Counter
from typing import Literal

from pydantic import BaseModel, Field

from rag.ingest import tenant_store
from rag.retriever import run

DEFAULT_TENANT = os.getenv("PORTFOLIO_TENANT", "persona-ai_ml_engineer")


class EvidenceFilters(BaseModel):
    types: list[Literal["cv", "case_study", "readme", "code", "review", "proposal", "upload"]] | None = None
    outcome: Literal["won", "replied", "ignored"] | None = None
    client_industry: str | None = None
    since: str | None = Field(None, description="ISO date; only items dated on or after this")


class EvidenceOut(BaseModel):
    id: str
    type: str
    source: str
    title: str
    project: str | None
    date: str | None
    outcome: str | None
    skills: list[str]
    snippet: str
    score: float


class SearchEvidenceOut(BaseModel):
    requirement: str
    variant: str
    results: list[EvidenceOut]
    no_evidence: bool = Field(description="True when nothing in the portfolio supports this requirement")


class CaseStudyOut(BaseModel):
    id: str
    title: str
    project: str | None
    client_industry: str | None
    date: str | None
    skills: list[str]
    text: str
    related: list[str] = Field(description="Other items (README, code, reviews, proposals) for the same project")


class SkillOut(BaseModel):
    skill: str
    evidence_count: int
    sources: list[str]


def _tenant(tenant: str | None) -> str:
    t = tenant or DEFAULT_TENANT
    if t.startswith("persona-") and not tenant_store.tenant_config(t).get("persona"):
        tenant_store.set_persona(t, t.removeprefix("persona-"))
    return t


def search_evidence(requirement: str, k: int = 5, filters: EvidenceFilters | None = None, tenant: str | None = None,
                    variant: str | None = None) -> SearchEvidenceOut:
    idx = tenant_store.sync(_tenant(tenant))
    f = filters or EvidenceFilters()
    res = run(idx, requirement, [requirement], variant=variant, k=max(k * 3, 10), types=f.types)
    out = []
    for e in res.evidence:
        it = idx.items[e.item_id]
        if f.outcome and it.outcome != f.outcome:
            continue
        if f.client_industry and (it.client_industry or "").lower() != f.client_industry.lower():
            continue
        if f.since and (it.date or "") < f.since:
            continue
        out.append(EvidenceOut(id=e.item_id, type=e.type, source=e.source, title=e.title, project=e.project,
                               date=e.date, outcome=e.outcome, skills=e.skills, snippet=e.snippet, score=e.score))
        if len(out) >= k:
            break
    return SearchEvidenceOut(requirement=requirement, variant=res.variant, results=out,
                             no_evidence=not out or requirement in res.no_evidence)


def get_case_study(id: str, tenant: str | None = None) -> CaseStudyOut:
    idx = tenant_store.sync(_tenant(tenant))
    it = idx.items.get(id)
    if it is None:
        raise ValueError(f"no portfolio item {id!r}")
    related = sorted(i.id for i in idx.items.values() if it.project and i.project == it.project and i.id != it.id)
    return CaseStudyOut(id=it.id, title=it.title, project=it.project, client_industry=it.client_industry, date=it.date,
                        skills=it.skills, text=it.text, related=related)


def list_skills(tenant: str | None = None) -> list[SkillOut]:
    idx = tenant_store.sync(_tenant(tenant))
    from rag.index.embed import tokenize
    cv = next((i for i in idx.items.values() if i.type == "cv"), None)
    vocab: set[str] = set()
    for it in idx.items.values():
        vocab |= {s for s in it.skills}
    if cv:
        for line in cv.text.splitlines():
            if "," in line and not line.startswith("-"):
                vocab |= {s.strip() for s in line.split(",") if 1 < len(s.strip()) < 30}
    counts: Counter = Counter()
    sources: dict[str, set[str]] = {}
    for it in idx.items.values():
        toks = set(tokenize(it.text))
        for s in vocab:
            st = set(tokenize(s))
            if st and st <= toks:
                counts[s] += 1
                sources.setdefault(s, set()).add(it.type)
    return [SkillOut(skill=s, evidence_count=c, sources=sorted(sources[s])) for s, c in counts.most_common()]


def get_item(id: str, tenant: str | None = None) -> str:
    idx = tenant_store.sync(_tenant(tenant))
    it = idx.items.get(id)
    if it is None:
        raise ValueError(f"no portfolio item {id!r}")
    head = f"# {it.title or it.id}\n\n- id: {it.id}\n- type: {it.type}\n- source: {it.source}\n"
    if it.outcome:
        head += f"- outcome: {it.outcome}\n"
    return head + "\n" + it.text
