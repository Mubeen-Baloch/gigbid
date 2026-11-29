"""Marketplace tool schemas: one normalised shape for both GigSim and live Upwork."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

UserId = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$", description="GigBid user id (tenant)")
IdemKey = Field(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9:._-]+$",
                description="Client-chosen key; retries with the same key never repeat the action")


class Budget(BaseModel):
    type: Literal["hourly", "fixed"]
    min: float
    max: float


class Job(BaseModel):
    id: str
    title: str
    description: str
    category: str | None = None
    skills: list[str] = []
    budget: Budget | None = None
    client_id: str | None = None
    posted_at: str | None = None
    connects_cost: int = 0
    proposals_count: int | None = None
    screening_questions: list[str] = []
    marketplace: str = "gigsim"


class JobList(BaseModel):
    jobs: list[Job]
    fetched_at: str | None = None


class ClientHistory(BaseModel):
    id: str
    name: str | None = None
    industry: str | None = None
    country: str | None = None
    payment_verified: bool | None = None
    total_spent: float | None = None
    hires: int | None = None
    avg_rating_given: float | None = None
    member_since: str | None = None
    jobs_posted: int | None = None
    recent_jobs: list[dict] = []


class ConnectsBalance(BaseModel):
    balance: int


class MarketStats(BaseModel):
    category: str
    budget_type: Literal["hourly", "fixed"]
    p25: float
    p75: float
    sample: str


class Thread(BaseModel):
    id: str
    client_id: str | None = None
    job_id: str | None = None
    proposal_id: str | None = None
    created_at: str | None = None


class Message(BaseModel):
    id: str
    sender: Literal["client", "freelancer"]
    body: str
    created_at: str | None = None


class ProposalSummary(BaseModel):
    id: str
    job_id: str
    status: str
    bid_amount: float | None = None
    connects_spent: int | None = None
    submitted_at: str | None = None


class MarketEvent(BaseModel):
    id: int
    type: str
    proposal_id: str
    at: str


class Policy(BaseModel):
    version: str
    max_proposal_chars: int
    high_competition_threshold: int | None = None
    high_competition_multiplier: float = 1.0
    notes: str = ""


# ---------------------------------------------------------------- write inputs
class ProposalDraftIn(BaseModel):
    user_id: str = UserId
    job_id: str = Field(min_length=1, max_length=64)
    cover_letter: str = Field(min_length=50, max_length=5000)
    bid_amount: float = Field(gt=0, le=100000)
    screening_answers: list[str] = Field(default_factory=list, max_length=10)
    idempotency_key: str = IdemKey
    approval_id: str = Field(min_length=1, max_length=128, description="Id of the human approval that authorised this")
    dry_run: bool = False


class SubmitIn(BaseModel):
    user_id: str = UserId
    proposal_id: str = Field(min_length=1, max_length=64)
    expected_connects: int = Field(ge=0, le=100, description="Connects the user approved; submit fails if higher")
    idempotency_key: str = IdemKey
    approval_id: str = Field(min_length=1, max_length=128)
    dry_run: bool = False


class SendMessageIn(BaseModel):
    user_id: str = UserId
    thread_id: str = Field(min_length=1, max_length=64)
    body: str = Field(min_length=1, max_length=5000)
    idempotency_key: str = IdemKey
    approval_id: str = Field(min_length=1, max_length=128)
    dry_run: bool = False


class WriteResult(BaseModel):
    status: Literal["dry_run", "draft", "submitted", "sent", "confirm_on_marketplace", "duplicate"]
    marketplace: str
    preview: dict = Field(default_factory=dict, description="Exactly what is (or would be) sent")
    connects_cost: int = 0
    proposal_id: str | None = None
    message_id: str | None = None
    balance_after: int | None = None
    idempotency_key: str
    replayed: bool = Field(False, description="True when this result was returned from a previous identical call")
