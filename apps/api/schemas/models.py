"""Request and response models: the typed API contract the TypeScript client is generated from."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    name: str = Field("", max_length=120)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    token: str
    user: UserOut


class UserOut(BaseModel):
    id: str
    email: str
    name: str
    persona: str | None
    onboarded: bool


class SavedSearch(BaseModel):
    name: str = "Search"
    query: str = ""
    skills: list[str] = []
    category: str | None = None


class SettingsModel(BaseModel):
    hourly_floor: float = Field(30, gt=0, le=1000)
    hourly_target: float = Field(50, gt=0, le=1000)
    weekly_connects_budget: int = Field(80, ge=0, le=2000)
    autonomy: Literal["suggest", "auto_skip"] = "suggest"
    saved_searches: list[SavedSearch] = []
    filters: dict[str, Any] = {}
    marketplace: Literal["gigsim", "upwork"] = "gigsim"
    timezone: str = "Asia/Karachi"


class OnboardingIn(BaseModel):
    persona: Literal["ai_ml_engineer", "fullstack_web", "data_analyst"] | None = None
    settings: SettingsModel = SettingsModel()
    connect_gigsim: bool = True


class AccountOut(BaseModel):
    provider: str
    connected: bool


class PortfolioItemOut(BaseModel):
    id: str
    type: str
    title: str
    source: str
    outcome: str | None = None
    date: str | None = None


class JobRow(BaseModel):
    job_id: str
    title: str
    category: str | None
    status: str
    stage: str
    fit: float | None
    risk: float | None
    is_scam: bool
    action: str | None
    price: float | None
    connects: int | None
    budget: dict | None = None
    skills: list[str] = []
    posted_at: str | None = None
    risk_flags: list[str] = []
    thread_id: str


class JobDetail(BaseModel):
    job: dict
    row: JobRow | None
    values: dict
    interrupt: dict | None
    next: list[str]
    thread_id: str


class DecisionIn(BaseModel):
    action: Literal["approve", "edit", "reject"]
    edited_text: str | None = Field(None, max_length=8000)
    edited_answers: list[str] | None = None
    reason: str | None = Field(None, max_length=1000)
    approved_connects: int | None = Field(None, ge=0, le=100)
    slot: dict | None = None


class AcceptedOut(BaseModel):
    accepted: bool = True
    thread_id: str
    status: str


class ParagraphIn(BaseModel):
    index: int = Field(ge=0, le=50)
    text: str = Field(max_length=8000)


class ParagraphOut(BaseModel):
    index: int
    text: str


class PipelineCard(BaseModel):
    job_id: str
    title: str
    price: float | None
    fit: float | None
    proposal_id: str | None
    updated_at: float


class PipelineOut(BaseModel):
    columns: dict[str, list[PipelineCard]]


class ThreadOut(BaseModel):
    thread_id: str
    job_id: str | None
    status: str
    intent: str | None
    last_message: str
    updated_at: float
    run_thread: str | None = None


class ThreadDetail(BaseModel):
    thread_id: str
    messages: list[dict]
    values: dict
    interrupt: dict | None
    run_thread: str | None


class RunOut(BaseModel):
    id: int
    thread_id: str
    kind: str
    op: str
    status: str
    trace_id: str
    started_at: float
    ended_at: float | None
    tokens: int
    usd: float
    trace_url: str | None = None


class RunDetail(BaseModel):
    thread_id: str
    values: dict
    interrupt: dict | None
    next: list[str]
    runs: list[RunOut]
    history: list[dict]


class ReplayIn(BaseModel):
    checkpoint_id: str


class AnalyticsOut(BaseModel):
    by_category: list[dict]
    connects_spent: int
    proposals_submitted: int
    replies: int
    hires: int
    reply_rate: float
    hire_rate: float
    cost_per_job_usd: float
    cost_per_proposal_usd: float
    p50_latency_s: float
    p95_latency_s: float
    top_rejection_reasons: list[dict]
    funnel: dict[str, int]
    declared_budgets: dict


class MemoryOut(BaseModel):
    style: list[dict]
    outcome: list[dict]


class HealthOut(BaseModel):
    ok: bool
    marketplace: dict
    profile: str
    mode: str


TokenOut.model_rebuild()
