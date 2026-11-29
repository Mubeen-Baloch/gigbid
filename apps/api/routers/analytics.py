"""Analytics: reply/hire rate by category, Connects vs outcomes, cost and latency, rejections."""
from __future__ import annotations

from collections import Counter, defaultdict

from fastapi import APIRouter, Depends
from sqlalchemy import select

from agent import settings
from apps.api import db
from apps.api.auth.security import current_user
from apps.api.schemas.models import AnalyticsOut
from evals.metrics import percentile

router = APIRouter(prefix="/analytics", tags=["analytics"])
SENT = {"submitted", "viewed", "replied", "interview", "hired", "lost"}


@router.get("", response_model=AnalyticsOut)
async def analytics(user: db.User = Depends(current_user)):
    async with db.Session() as s:
        jobs = (await s.scalars(select(db.Job).where(db.Job.user_id == user.id))).all()
        runs = (await s.scalars(select(db.Run).where(db.Run.user_id == user.id, db.Run.kind == "bid"))).all()
    sent = [j for j in jobs if j.stage in SENT and j.proposal_id]
    replied = [j for j in sent if j.stage in {"replied", "interview", "hired"}]
    hired = [j for j in sent if j.stage == "hired"]
    cats: dict[str, dict] = defaultdict(lambda: {"submitted": 0, "replied": 0, "hired": 0, "connects": 0})
    for j in sent:
        c = cats[j.category or "other"]
        c["submitted"] += 1
        c["connects"] += j.connects or 0
        c["replied"] += j.stage in {"replied", "interview", "hired"}
        c["hired"] += j.stage == "hired"
    by_cat = [{"category": k, **v, "reply_rate": round(v["replied"] / v["submitted"], 3) if v["submitted"] else 0}
              for k, v in sorted(cats.items())]
    analysed = {r.thread_id for r in runs if r.op == "start"}
    usd_total = sum(r.usd for r in runs)
    lat = [r.ended_at - r.started_at for r in runs if r.ended_at and r.op == "start"]
    rejects = Counter((j.reject_reason or "").strip().lower() for j in jobs if j.status == "rejected" and j.reject_reason)
    funnel = {"seen": len(jobs), "analysed": len(analysed), "recommended_bid": sum(j.action == "bid" for j in jobs),
              "approved_and_sent": len(sent), "viewed": sum(j.stage in {"viewed", "replied", "interview", "hired"} for j in sent),
              "replied": len(replied), "interview": sum(j.stage in {"interview", "hired"} for j in sent), "hired": len(hired)}
    return AnalyticsOut(
        by_category=by_cat, connects_spent=sum(j.connects or 0 for j in sent), proposals_submitted=len(sent),
        replies=len(replied), hires=len(hired), reply_rate=round(len(replied) / len(sent), 3) if sent else 0.0,
        hire_rate=round(len(hired) / len(sent), 3) if sent else 0.0,
        cost_per_job_usd=round(usd_total / len(analysed), 6) if analysed else 0.0,
        cost_per_proposal_usd=round(usd_total / len(sent), 6) if sent else 0.0,
        p50_latency_s=round(percentile(lat, 0.5), 2), p95_latency_s=round(percentile(lat, 0.95), 2),
        top_rejection_reasons=[{"reason": r, "count": n} for r, n in rejects.most_common(5)],
        funnel=funnel, declared_budgets=settings.get("budgets.declared"))
