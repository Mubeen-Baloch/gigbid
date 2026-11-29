"""Job inbox and job detail."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select

from agent import runner as R
from apps.api import db
from apps.api.auth.security import current_user
from apps.api.schemas.models import AcceptedOut, JobDetail, JobRow
from apps.api.services import services

router = APIRouter(prefix="/jobs", tags=["jobs"])


def row_out(j: db.Job, flags: list[str] | None = None) -> JobRow:
    d = j.data or {}
    return JobRow(job_id=j.job_id, title=j.title, category=j.category, status=j.status, stage=j.stage, fit=j.fit,
                  risk=j.risk, is_scam=bool(j.is_scam), action=j.action, price=j.price, connects=j.connects,
                  budget=d.get("budget"), skills=d.get("skills", []), posted_at=d.get("posted_at"),
                  risk_flags=flags or [], thread_id=R.bid_thread(j.user_id, j.job_id))


@router.get("", response_model=list[JobRow])
async def inbox(status: str | None = None, action: str | None = None, min_fit: float = Query(0, ge=0, le=1),
                q: str = "", limit: int = Query(100, le=500), user: db.User = Depends(current_user)):
    async with db.Session() as s:
        stmt = select(db.Job).where(db.Job.user_id == user.id, db.Job.status != "duplicate")
        if status:
            stmt = stmt.where(db.Job.status == status)
        if action:
            stmt = stmt.where(db.Job.action == action)
        rows = (await s.scalars(stmt.order_by(db.Job.updated_at.desc()).limit(limit))).all()
    out = []
    for j in rows:
        if (j.fit or 0) < min_fit or (q and q.lower() not in (j.title + " " + str(j.data.get("description", ""))).lower()):
            continue
        out.append(row_out(j))
    out.sort(key=lambda r: (r.status != "awaiting_approval", -(r.fit or 0)))
    return out


@router.get("/{job_id}", response_model=JobDetail)
async def detail(job_id: str, user: db.User = Depends(current_user)):
    async with db.Session() as s:
        j = await s.scalar(select(db.Job).where(db.Job.user_id == user.id, db.Job.job_id == job_id))
    tid = R.bid_thread(user.id, job_id)
    snap = await services.runner.snapshot("bid", tid)
    if not j and not snap["values"]:
        raise HTTPException(404, "job not found")
    v = snap["values"] or {}
    flags = [f["kind"] for f in ((v.get("analyses") or {}).get("risk") or {}).get("flags", [])]
    return JobDetail(job=v.get("job") or (j.data if j else {}), row=row_out(j, flags) if j else None, values=v,
                     interrupt=snap["interrupt"], next=snap["next"], thread_id=tid)


@router.post("/{job_id}/analyze", response_model=AcceptedOut)
async def analyze(job_id: str, force: bool = False, user: db.User = Depends(current_user)):
    async with db.Session() as s:
        j = await s.scalar(select(db.Job).where(db.Job.user_id == user.id, db.Job.job_id == job_id))
        if not j:
            s.add(db.Job(user_id=user.id, job_id=job_id, status="queued"))
            await s.commit()
    await services.enqueue("analyse_job", user.id, job_id, force)
    return AcceptedOut(thread_id=R.bid_thread(user.id, job_id), status="queued")


@router.post("/{job_id}/skip", response_model=JobRow)
async def skip(job_id: str, user: db.User = Depends(current_user)):
    async with db.Session() as s:
        j = await s.scalar(select(db.Job).where(db.Job.user_id == user.id, db.Job.job_id == job_id))
        if not j:
            raise HTTPException(404, "job not found")
        j.status, j.stage, j.action = "skipped", "skipped", "skip"
        await s.commit()
    return row_out(j)


@router.post("/scout", response_model=dict)
async def scout_now(user: db.User = Depends(current_user)):
    await services.enqueue("scout_user", user.id)
    return {"queued": True}
