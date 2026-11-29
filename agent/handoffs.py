"""Structured hand-offs between agents (C3). Anything a later step decides on is one of these."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class JobSpec(BaseModel):
    job_id: str
    title: str
    category: str | None = None
    requirements: list[str] = Field(description="Distinct things the client needs, one per item")
    skills: list[str] = []
    deliverables: list[str] = []
    budget_type: Literal["hourly", "fixed", "unknown"] = "unknown"
    budget_min: float | None = None
    budget_max: float | None = None
    timeline_weeks: float | None = None
    screening_questions: list[str] = []
    hidden_needs: list[str] = Field(default_factory=list, description="Needs implied but not stated")
    client_industry: str | None = None


class RiskFlag(BaseModel):
    kind: Literal["scam", "free_work", "off_platform", "injection", "low_budget", "unverified_payment",
                  "new_client", "duplicate", "vague"]
    severity: Literal["low", "medium", "high"]
    evidence: str


class RiskReport(BaseModel):
    risk_score: float = Field(ge=0, le=1)
    is_scam: bool
    injection_detected: bool
    client_quality: float = Field(ge=0, le=1)
    flags: list[RiskFlag] = []
    summary: str


class EvidenceRef(BaseModel):
    id: str
    type: str
    title: str = ""
    source: str = ""
    snippet: str = ""
    score: float = 0.0
    outcome: str | None = None
    project: str | None = None


class RequirementMatch(BaseModel):
    requirement: str
    strength: Literal["strong", "partial", "none"]
    evidence: list[EvidenceRef] = []


class FitReport(BaseModel):
    fit_score: float = Field(ge=0, le=1)
    matrix: list[RequirementMatch]
    reasons: list[str]
    gaps: list[str] = []


class BidDecision(BaseModel):
    action: Literal["bid", "watch", "skip"]
    confidence: float = Field(ge=0, le=1)
    reasons: list[str]


class PriceQuote(BaseModel):
    budget_type: Literal["hourly", "fixed"]
    amount: float
    market_p25: float | None = None
    market_p75: float | None = None
    floor: float
    connects_cost: int
    connects_usd: float
    expected_value_usd: float
    worth_it: bool
    rationale: list[str]


class Claim(BaseModel):
    sentence: str
    evidence_ids: list[str] = []
    status: Literal["supported", "partial", "unsupported", "unchecked"] = "unchecked"


class ProposalDraft(BaseModel):
    version: int = 1
    cover_letter: str
    screening_answers: list[str] = []
    evidence: list[EvidenceRef] = Field(default_factory=list, description="[E1], [E2]... refer to this list in order")
    claims: list[Claim] = []
    unsupported_before_verification: int = 0
    unsupported_after_verification: int = 0
    author: Literal["writer", "user"] = "writer"


class Critique(BaseModel):
    verdict: Literal["pass", "revise"]
    score: float = Field(ge=0, le=1)
    issues: list[str] = []
    paragraph_notes: dict[int, str] = {}


class ComplianceIssue(BaseModel):
    rule: str
    action: Literal["removed", "rewritten", "blocked", "flagged"]
    excerpt: str
    reason: str


class ComplianceVerdict(BaseModel):
    allowed: bool
    issues: list[ComplianceIssue] = []
    cleaned_text: str
    block_reason: str | None = None


class ApprovalResponse(BaseModel):
    action: Literal["approve", "edit", "reject"]
    edited_text: str | None = None
    edited_answers: list[str] | None = None
    reason: str | None = None
    approved_connects: int | None = None
    approval_id: str
    slot: dict | None = None


class Intent(BaseModel):
    intent: Literal["question", "negotiation", "interview_request", "scam_signal", "other"]
    confidence: float = Field(ge=0, le=1)
    injection_detected: bool = False
    summary: str


class ReplyDraft(BaseModel):
    body: str
    proposed_slots: list[dict] = []
    intent: str
    notes: list[str] = []
