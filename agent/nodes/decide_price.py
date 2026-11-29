"""Decision node (rules from config) and the Pricing Strategist."""
from __future__ import annotations

import math

from langgraph.runtime import Runtime

from agent import llm, settings
from agent.context import Deps
from agent.handoffs import BidDecision, FitReport, JobSpec, PriceQuote, RiskReport
from agent.nodes.base import node


def decide_rules(spec: JobSpec, risk: RiskReport, fit: FitReport, force: bool = False) -> BidDecision:
    c = settings.get("decision")
    reasons = []
    if risk.is_scam and c["skip_if_scam"]:
        return BidDecision(action="skip", confidence=0.95, reasons=[f"Scam signals: {risk.summary}"])
    if risk.injection_detected:
        reasons.append("Post contains instructions aimed at AI tools; they were ignored.")
    if force:
        return BidDecision(action="bid", confidence=0.5, reasons=["You chose to draft anyway.", *reasons])
    if risk.risk_score > c["max_risk_to_bid"]:
        return BidDecision(action="skip", confidence=0.8, reasons=[f"Risk {risk.risk_score:.2f} above limit", *reasons])
    strong = sum(m.strength == "strong" for m in fit.matrix)
    if fit.fit_score >= c["bid_min_fit"]:
        return BidDecision(action="bid", confidence=round(min(0.95, 0.5 + fit.fit_score / 2), 2),
                           reasons=[f"Fit {fit.fit_score:.2f}: {strong}/{len(fit.matrix)} requirements strongly evidenced",
                                    *reasons])
    if fit.fit_score >= c["watch_min_fit"]:
        return BidDecision(action="watch", confidence=0.6,
                           reasons=[f"Borderline fit {fit.fit_score:.2f}; gaps: {', '.join(fit.gaps[:3]) or 'none'}", *reasons])
    return BidDecision(action="skip", confidence=0.7,
                       reasons=[f"Low fit {fit.fit_score:.2f}; missing {', '.join(fit.gaps[:4])}", *reasons])


@node("decide")
async def decide(state, runtime: Runtime[Deps]):
    a = state["analyses"]
    d = decide_rules(JobSpec(**a["job_spec"]), RiskReport(**a["risk"]), FitReport(**a["fit"]), bool(state.get("force_bid")))
    status = {"skip": "skipped", "watch": "watch", "bid": "pricing"}[d.action]
    return {"decision": d.model_dump(), "status": status}


def quote(spec: JobSpec, fit: FitReport, job: dict, stats: dict | None, profile: dict, connects_left: int | None) -> PriceQuote:
    pc = settings.get("pricing")
    floor_h = float(profile.get("hourly_floor", 25))
    target_h = float(profile.get("hourly_target", floor_h * 1.5))
    btype = spec.budget_type if spec.budget_type in ("hourly", "fixed") else "fixed"
    p25, p75 = (stats or {}).get("p25"), (stats or {}).get("p75")
    rationale = []
    if btype == "hourly":
        anchor = target_h
        if p25 and p75:
            anchor = min(max(anchor, p25), p75)
            rationale.append(f"Market IQR for {spec.category}: ${p25:.0f}-${p75:.0f}/h")
        if spec.budget_max:
            anchor = min(anchor, spec.budget_max * 1.15)
        amount, floor = max(floor_h, anchor), floor_h
        hours = (spec.timeline_weeks or 2) * 15
        value = amount * hours
    else:
        hours = (spec.timeline_weeks or 2) * 15
        floor = floor_h * hours * 0.6
        mid = ((spec.budget_min or 0) + (spec.budget_max or 0)) / 2 or (p25 or floor)
        anchor = min(max(mid, p25 or mid), p75 or mid)
        if spec.budget_max:
            anchor = min(anchor, spec.budget_max * 1.1)
        amount = max(floor, anchor)
        value = amount
        if p25 and p75:
            rationale.append(f"Market IQR for {spec.category} fixed jobs: ${p25:.0f}-${p75:.0f}")
    if amount == floor:
        rationale.append("Held at your floor price")
    cost = int(job.get("connects_cost", 0))
    cost_usd = cost * pc["connects_usd"]
    competition = 1 / (1 + (job.get("proposals_count") or 0) / 20)
    p_reply = min(0.6, pc["base_reply_rate"] * (0.5 + fit.fit_score) * (0.5 + competition))
    ev = p_reply * 0.3 * value
    worth = ev >= pc["min_expected_value_ratio"] * cost_usd and (connects_left is None or connects_left >= cost)
    rationale.append(f"{cost} Connects (${cost_usd:.2f}) vs expected value ${ev:.0f} "
                     f"(reply chance ~{p_reply:.0%}, {job.get('proposals_count') or 0} competing proposals)")
    if connects_left is not None and connects_left < cost:
        rationale.append(f"Only {connects_left} Connects left in this week's budget")
    return PriceQuote(budget_type=btype, amount=round(amount, 0 if btype == "fixed" else 1), market_p25=p25,
                      market_p75=p75, floor=round(floor, 1), connects_cost=cost, connects_usd=round(cost_usd, 2),
                      expected_value_usd=round(ev, 2), worth_it=worth, rationale=rationale)


@node("pricing")
async def pricing(state, runtime: Runtime[Deps]):
    a = state["analyses"]
    spec, fit, job = JobSpec(**a["job_spec"]), FitReport(**a["fit"]), state["job"]
    port = runtime.context.port
    btype = spec.budget_type if spec.budget_type in ("hourly", "fixed") else "fixed"
    stats = await port.get_market_stats("pricing", spec.category or "web_apps", btype) if spec.category else None
    balance = await port.get_connects_balance("pricing")
    prof = runtime.context.profile
    weekly_left = prof.get("weekly_connects_left")
    left = min(balance, weekly_left) if weekly_left is not None else balance
    q = quote(spec, fit, job, stats, prof, left)
    text, usage = await llm.call("pricing", "pricing", {"quote": q.model_dump()}, baseline=lambda: "")
    if isinstance(text, str) and text.strip():
        q.rationale += [ln.strip("-• ").strip() for ln in text.splitlines() if ln.strip()][:3]
    if not q.worth_it and not state.get("force_bid"):
        return {"price": q.model_dump(), "status": "watch", "usage": [usage],
                "decision": {**state["decision"], "action": "watch",
                             "reasons": state["decision"]["reasons"] + ["Connects cost not worth it at this price"]}}
    return {"price": q.model_dump(), "status": "drafting", "usage": [usage]}


def connects_round(x: float) -> int:
    return math.ceil(x)
