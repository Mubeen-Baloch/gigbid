"""Arq worker: `arq worker.main.WorkerSettings` (docker compose service `worker`)."""
from __future__ import annotations

import os

from arq import cron
from arq.connections import RedisSettings

from agent import settings
from agent.observability import setup_logging
from apps.api.services import Services
from worker import tasks


async def startup(ctx):
    setup_logging()
    svc = Services()
    os.environ.setdefault("TASK_BACKEND", "arq")
    await svc.start()
    ctx["services"] = svc


async def shutdown(ctx):
    await ctx["services"].stop()


def _minutes(every: int) -> set[int]:
    return set(range(0, 60, max(1, every))) if every < 60 else {0}


interval = settings.get("scheduler.upwork_interval_minutes") if settings.get("marketplace.mode") == "upwork" \
    else settings.get("scheduler.gigsim_interval_minutes")


class WorkerSettings:
    functions = [tasks.analyse_job, tasks.resume_thread, tasks.draft_reply, tasks.scout_user, tasks.sync_user]
    cron_jobs = [
        cron(tasks.scout_all, minute=_minutes(interval), run_at_startup=False),
        cron(tasks.sync_all, minute=set(range(0, 60, 10))),
        cron(tasks.retry_queued, minute=set(range(5, 60, 15))),
    ]
    on_startup, on_shutdown = startup, shutdown
    redis_settings = RedisSettings.from_dsn(os.getenv("REDIS_URL", "redis://redis:6379"))
    max_jobs = 4
    job_timeout = 600
    keep_result = 3600
