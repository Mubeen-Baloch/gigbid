from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ItemType = Literal["cv", "case_study", "readme", "code", "review", "proposal", "upload"]


class Item(BaseModel):
    """One portfolio item (a case study, a README, a past proposal...). Gold labels use these ids."""
    id: str
    persona: str
    type: ItemType
    source: str
    title: str = ""
    project: str | None = None
    skills: list[str] = []
    date: str | None = None
    client_industry: str | None = None
    outcome: Literal["won", "replied", "ignored"] | None = None
    text: str


class Chunk(BaseModel):
    id: str            # "<item_id>#<n>"
    item_id: str
    text: str          # what gets embedded / BM25-indexed
    raw: str           # original text shown to the writer
    meta: dict = Field(default_factory=dict)


class Evidence(BaseModel):
    """What retrieval hands to agents: an item, the matching snippet and why it matched."""
    item_id: str
    type: str
    source: str
    title: str = ""
    project: str | None = None
    date: str | None = None
    outcome: str | None = None
    skills: list[str] = []
    snippet: str
    score: float
    requirement: str | None = None
