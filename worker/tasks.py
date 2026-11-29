"""Background work (E1): scouting, long agent runs and marketplace sync run here, never in requests.

Each task is idempotent: analyse_job is a no-op for a job that already has a thread, the
arq job id dedupes concurrent enqueues, and submits are protected by idempotency keys.
"""
from __future__ import annotations

import logging

from sqlalchemy import select

from apps.api import db

log = logging.getLogger("gigbid.worker")


def _svc(ctx):
    return ctx["services"]


async def analyse_job(ctx, user_id: str, job_id: str, force: bool = False):
    snap = await _svc(ctx).run_bid(user_id, job_id, force=force)
    return (snap.get("values") or {}).get("status")


async def resume_thread(ctx, user_id: str, kind: str, thread_id: str, response: dict):
    snap = await _svc(ctx).resume(user_id, kind, thread_id, response)
    return (snap.get("values") or {}).get("status")


async def draft_reply(ctx, user_id: str, thread_id: str):
    snap = await _svc(ctx).start_conversation(user_id, thread_id)
    return (snap.get("values") or {}).get("status")


async def scout_user(ctx, user_id: str):
    return await _svc(ctx).scout_user(user_id)


async def sync_user(ctx, user_id: str):
    return await _svc(ctx).sync_events(user_id)


async def _users():
    async with db.Session() as s:
        return list((await s.scalars(select(db.User.id).where(db.User.onboarded == 1))).all())


async def scout_all(ctx):
    for u in await _users():
        try:
            await scout_user(ctx, u)
        except Exception:  # noqa: BLE001 - one user's failure must not stop the others
            log.exception("scout failed for %s", u)


async def sync_all(ctx):
    for u in await _users():
        try:
            await sync_user(ctx, u)
        except Exception:  # noqa: BLE001
            log.exception("sync failed for %s", u)


async def retry_queued(ctx):
    """Recover degraded jobs once the marketplace is back."""
    async with db.Session() as s:
        rows = (await s.execute(select(db.Job.user_id, db.Job.job_id).where(db.Job.status == "degraded_queued"))).all()
    for u, j in rows:
        try:
            await analyse_job(ctx, u, j)
        except Exception:  # noqa: BLE001
            log.info("still degraded: %s/%s", u, j)
            break
