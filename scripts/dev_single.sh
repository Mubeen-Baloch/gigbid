#!/usr/bin/env bash
# One-process stack for demos, e2e tests and free hosts: API + web build + in-process MCP servers + GigSim.
set -euo pipefail
export MCP_MODE=inprocess GIGSIM_INPROCESS=1 TASK_BACKEND=inline
export GIGBID_PROFILE="${GIGBID_PROFILE:-fake}"
export DATABASE_URL="${DATABASE_URL:-sqlite+aiosqlite:///data/processed/gigbid.sqlite}"
export CHECKPOINT_URL="${CHECKPOINT_URL:-sqlite:///data/processed/checkpoints.sqlite}"
export REVIEWER_EMAIL="${REVIEWER_EMAIL:-reviewer@gigbid.dev}" REVIEWER_PASSWORD="${REVIEWER_PASSWORD:-review-gigbid-2026}"
export CORS_ORIGINS="${CORS_ORIGINS:-http://localhost:5173,http://localhost:8000}"
exec uvicorn apps.api.main:app --host 0.0.0.0 --port "${PORT:-8000}"
