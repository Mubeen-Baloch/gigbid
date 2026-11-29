"""GigBid API (FastAPI). `uvicorn apps.api.main:app --port 8000`

Serves the built web app from apps/web/dist when present, so one container can serve both.
"""
from __future__ import annotations

import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from agent.mcp_client import ServerUnavailable
from agent.observability import setup_logging, trace_id_var
from apps.api import db
from apps.api.routers import analytics, approvals, auth, jobs, messages, proposals, runs
from apps.api.routers import settings as settings_router
from apps.api.services import services

WEB_DIST = Path(__file__).resolve().parents[1] / "web" / "dist"


async def seed_reviewer() -> None:
    """Reviewer login preloaded with a persona (E6). Credentials come from the environment."""
    email, pw = os.getenv("REVIEWER_EMAIL"), os.getenv("REVIEWER_PASSWORD")
    if not (email and pw):
        return
    from apps.api.auth import token_store
    from apps.api.auth.security import hash_password
    from rag.ingest import tenant_store
    persona = os.getenv("REVIEWER_PERSONA", "ai_ml_engineer")
    async with db.Session() as s:
        if await s.scalar(select(db.User).where(db.User.email == email.lower())):
            return
        s.add(db.User(id="reviewer", email=email.lower(), name="Reviewer", password_hash=hash_password(pw),
                      persona=persona, onboarded=1))
        await s.commit()
    tenant_store.set_persona("reviewer", persona)
    token_store.put("reviewer", "gigsim", {"token": f"sim-{persona}"})
    from agent.nodes.analysis import HIDDEN_NEEDS  # noqa: F401  (warm imports)
    await services.put_settings("reviewer", {"hourly_floor": 35, "hourly_target": 55})


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    await services.start()
    await seed_reviewer()
    yield
    await services.stop()


app = FastAPI(title="GigBid API", version="1.0.0", lifespan=lifespan,
              description="Multi-agent freelancer copilot. Every proposal and message waits for human approval.")
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:5173").split(","),
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"], expose_headers=["X-Trace-Id"])


@app.middleware("http")
async def trace_mw(request: Request, call_next):
    tid = request.headers.get("x-trace-id") or uuid.uuid4().hex
    tok = trace_id_var.set(tid)
    try:
        resp = await call_next(request)
    finally:
        trace_id_var.reset(tok)
    resp.headers["X-Trace-Id"] = tid
    return resp


@app.exception_handler(ServerUnavailable)
async def unavailable(_: Request, exc: ServerUnavailable):
    return JSONResponse({"detail": "marketplace unavailable", "error": str(exc), "degraded": True}, status_code=503)


@app.exception_handler(PermissionError)
async def forbidden(_: Request, exc: PermissionError):
    return JSONResponse({"detail": str(exc)}, status_code=403)


API = "/api"
for r in (auth.router, jobs.router, proposals.router, approvals.router, messages.router, runs.router,
          analytics.router, settings_router.router):
    app.include_router(r, prefix=API)

if WEB_DIST.exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        f = WEB_DIST / path
        return FileResponse(f if path and f.is_file() else WEB_DIST / "index.html")
