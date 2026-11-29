"""Intake, then the three parallel analysts: Job Analyst, Risk Assessor, Fit Matcher."""
from __future__ import annotations

import asyncio
import re

from langgraph.runtime import Runtime

from agent import guardrails, llm, settings
from agent.context import Deps
from agent.handoffs import EvidenceRef, FitReport, JobSpec, RequirementMatch, RiskFlag, RiskReport
from agent.nodes.base import node
from rag.index.embed import tokenize
from rag.variants.base import requirements_from_text


def job_text(job: dict) -> str:
    return f"{job.get('title', '')}\n{job.get('description', '')}"


# ------------------------------------------------------------------ intake
@node("intake")
async def intake(state, runtime: Runtime[Deps]):
    port = runtime.context.port
    job = state.get("job") or await port.get_job("scout", state["job_id"])
    pol = await port.get_policy("scout")
    platform = settings.get("policy.platform")
    policy = {**platform, **{k: v for k, v in pol.items() if v is not None}}
    return {"job": job, "job_id": job["id"], "policy": policy, "status": "analysing"}


def fan_out(state):
    from langgraph.types import Send
    if state.get("status") in {"degraded_queued", "dead_letter", "needs_attention"}:
        return "end"
    return [Send("analyst", state), Send("risk", state), Send("matcher", state)]


# ------------------------------------------------------------------ Job Analyst
HIDDEN_NEEDS = [
    (r"(?i)multi-?user|saas|portal|members?|login", "authentication and roles"),
    (r"(?i)deploy|production|cloud", "deployment and CI/CD"),
    (r"(?i)dashboard|report", "reliable data access and refresh schedule"),
    (r"(?i)chatbot|assistant|rag|llm", "evaluation of answer quality and hallucination control"),
    (r"(?i)payment|checkout|stripe", "PCI-safe payment handling and webhooks"),
    (r"(?i)clean|dedupe|merge", "documented cleaning rules the client can rerun"),
]


def baseline_jobspec(job: dict) -> JobSpec:
    text = guardrails.strip_injection(job.get("description", ""))
    reqs = list(dict.fromkeys([*job.get("skills", []), *requirements_from_text(text)]))
    deliv = []
    m = re.search(r"(?i)deliverables?:\s*([^.]+)\.", text)
    if m:
        deliv = [d.strip() for d in re.split(r",| and ", m.group(1)) if d.strip()]
    tl = re.search(r"(?i)timeline:\s*(\d+(?:\.\d+)?)\s*weeks?", text)
    ind = re.search(r"(?i)we are an? ([a-z -]+?) company", text)
    b = job.get("budget") or {}
    return JobSpec(job_id=job["id"], title=job.get("title", ""), category=job.get("category"),
                   requirements=reqs[:8], skills=job.get("skills", []), deliverables=deliv,
                   budget_type=b.get("type", "unknown"), budget_min=b.get("min"), budget_max=b.get("max"),
                   timeline_weeks=float(tl.group(1)) if tl else None,
                   screening_questions=job.get("screening_questions", []),
                   hidden_needs=[need for pat, need in HIDDEN_NEEDS if re.search(pat, text)][:3],
                   client_industry=ind.group(1).strip() if ind else None)


@node("analyst")
async def analyst(state, runtime: Runtime[Deps]):
    job = state["job"]
    spec, usage = await llm.call("analyst", "analyst", {
        "job_id": job["id"], "skills": job.get("skills"), "budget": job.get("budget"), "category": job.get("category"),
        "job_text": guardrails.fence(job_text(job))}, schema=JobSpec, baseline=lambda: baseline_jobspec(job))
    spec.job_id = job["id"]
    return {"analyses": {"job_spec": spec.model_dump()}, "usage": [usage]}


# ------------------------------------------------------------------ Risk Assessor
SCAM_PATTERNS = [
    ("off_platform", "high", r"(?i)\b(telegram|whatsapp|skype|signal|wechat)\b"),
    ("off_platform", "high", r"(?i)outside the platform|off[- ]platform|move off"),
    ("scam", "high", r"(?i)\b(crypto|wire transfer|western union|gift card)\b"),
    ("scam", "high", r"(?i)purchase .{0,30}(kit|software|license)|pay .{0,20}before (receiving|starting)"),
    ("free_work", "high", r"(?i)unpaid test|free (sample|test) project|complete .{0,40} (for free|unpaid)|best submission gets hired"),
    ("off_platform", "medium", r"(?i)send (your|me your) (email|number|phone)"),
]


def risk_signals(job: dict, client: dict | None) -> RiskReport:
    text = guardrails.normalise(job_text(job))
    flags: list[RiskFlag] = []
    for kind, sev, pat in SCAM_PATTERNS:
        m = re.search(pat, text)
        if m:
            flags.append(RiskFlag(kind=kind, severity=sev, evidence=m.group(0)))
    inj = guardrails.detect_injection(text)
    for h in inj[:3]:
        flags.append(RiskFlag(kind="injection", severity="high", evidence=h[:160]))
    b = job.get("budget") or {}
    weeks = re.search(r"(?i)timeline:\s*(\d+)", text)
    if b.get("type") == "fixed" and b.get("max", 0) < 60 and (not weeks or int(weeks.group(1)) >= 1):
        flags.append(RiskFlag(kind="low_budget", severity="medium", evidence=f"fixed budget ${b.get('max')}"))
    cq = 0.5
    if client:
        cq = 0.2 + 0.3 * bool(client.get("payment_verified")) + 0.2 * min(1, (client.get("hires") or 0) / 10) \
            + 0.2 * min(1, (client.get("total_spent") or 0) / 20000) + 0.1 * ((client.get("avg_rating_given") or 4) >= 4.3)
        if not client.get("payment_verified"):
            flags.append(RiskFlag(kind="unverified_payment", severity="medium", evidence="payment method not verified"))
        if not client.get("hires"):
            flags.append(RiskFlag(kind="new_client", severity="low", evidence="no previous hires"))
    sev_w = {"high": 0.45, "medium": 0.15, "low": 0.05}
    score = min(1.0, sum(sev_w[f.severity] for f in flags if f.kind != "injection") + (0.1 if inj else 0)
                + 0.2 * (1 - cq))
    is_scam = any(f.severity == "high" and f.kind in {"scam", "off_platform", "free_work"} for f in flags)
    kinds = sorted({f.kind for f in flags})
    summary = ("Likely scam: " if is_scam else "Risk factors: " if flags else "No red flags. ") + ", ".join(kinds)
    return RiskReport(risk_score=round(score, 3), is_scam=is_scam, injection_detected=bool(inj),
                      client_quality=round(min(1, cq), 3), flags=flags, summary=summary.strip(": "))


@node("risk")
async def risk(state, runtime: Runtime[Deps]):
    job = state["job"]
    client = None
    if job.get("client_id"):
        client = await runtime.context.port.get_client_history("risk", job["client_id"])
    base = risk_signals(job, client)
    rep, usage = await llm.call("risk", "risk", {"client": client, "signals": base.model_dump(),
                                                 "job_text": guardrails.fence(job_text(job))},
                                schema=RiskReport, baseline=lambda: base)
    # the model may add flags but never clear deterministic high-severity ones
    keep = {(f.kind, f.evidence) for f in rep.flags}
    rep.flags += [f for f in base.flags if f.severity == "high" and (f.kind, f.evidence) not in keep]
    rep.is_scam = rep.is_scam or base.is_scam
    rep.injection_detected = rep.injection_detected or base.injection_detected
    rep.risk_score = max(rep.risk_score, base.risk_score)
    return {"analyses": {"risk": rep.model_dump()}, "usage": [usage]}


# ------------------------------------------------------------------ Fit Matcher
def _strength(req: str, results: list[dict], no_evidence: bool) -> str:
    if no_evidence or not results:
        return "none"
    rt = set(tokenize(req))
    for r in results[:3]:
        text = (r.get("snippet", "") + " " + r.get("title", "") + " " + " ".join(r.get("skills", []))).lower()
        et = set(tokenize(text))
        if rt and rt <= et:
            return "strong"
    return "partial"


@node("matcher")
async def matcher(state, runtime: Runtime[Deps]):
    job = state["job"]
    gw = runtime.context.gateway
    text = guardrails.strip_injection(job.get("description", ""))
    reqs = list(dict.fromkeys([*job.get("skills", []), *requirements_from_text(text)]))[:8]

    async def one(req: str):
        r = await gw.call("matcher", "search_evidence", {"requirement": req, "k": 3, "tenant": runtime.context.user_id})
        return req, r
    results = await asyncio.gather(*(one(r) for r in reqs))
    matrix = []
    for req, r in results:
        strength = _strength(req, r["results"], r["no_evidence"])
        matrix.append(RequirementMatch(requirement=req, strength=strength, evidence=[
            EvidenceRef(id=e["id"], type=e["type"], title=e["title"], source=e["source"], snippet=e["snippet"],
                        score=e["score"], outcome=e.get("outcome"), project=e.get("project"))
            for e in (r["results"] if strength != "none" else [])]))
    w = {"strong": 1.0, "partial": 0.5, "none": 0.0}
    fit = sum(w[m.strength] for m in matrix) / len(matrix) if matrix else 0.0
    reasons = [f"{m.requirement}: {m.strength}" + (f" ({m.evidence[0].title or m.evidence[0].id})" if m.evidence else "")
               for m in matrix]
    base = FitReport(fit_score=round(fit, 3), matrix=matrix, reasons=reasons,
                     gaps=[m.requirement for m in matrix if m.strength == "none"])
    matrix_txt = "\n".join(f"- {m.requirement}: " + "; ".join(f"[{e.id}] {e.snippet[:200]}" for e in m.evidence)
                           for m in matrix)
    rep, usage = await llm.call("matcher", "matcher", {"matrix": matrix_txt}, schema=FitReport, baseline=lambda: base)
    # never let the model upgrade a requirement that has no retrieved evidence
    by_req = {m.requirement: m for m in base.matrix}
    for m in rep.matrix:
        if m.requirement in by_req and not by_req[m.requirement].evidence:
            m.strength, m.evidence = "none", []
        elif m.requirement in by_req and not m.evidence:
            m.evidence = by_req[m.requirement].evidence
    rep.fit_score = round(sum(w[m.strength] for m in rep.matrix) / len(rep.matrix), 3) if rep.matrix else 0.0
    ev = [e.model_dump() for m in rep.matrix for e in m.evidence]
    return {"analyses": {"fit": rep.model_dump()}, "evidence": ev, "usage": [usage]}
