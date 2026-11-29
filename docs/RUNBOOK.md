# Runbook

## Run it

| Goal | Command |
|---|---|
| Everything, offline, one process | `make dev` (fake models, in-process MCP servers and GigSim, http://localhost:8000) |
| Same on real open models | `GROQ_API_KEY=... make demo` |
| Full multi-service stack | `cp .env.example .env` then `docker compose up --build` (web on :8080, API :8000, Phoenix traces :6006) |
| Local models | `docker compose exec ollama ollama pull qwen3:8b && ollama pull qwen3:4b && ollama pull nomic-embed-text`, then `GIGBID_PROFILE=local GIGBID_EMBED_BACKEND=ollama` |

Reviewer login is created at startup from `REVIEWER_EMAIL` / `REVIEWER_PASSWORD`, preloaded with the
`REVIEWER_PERSONA` portfolio and a connected GigSim account.

## Scheduling and polite polling

| Job | Interval | Why |
|---|---|---|
| Scout (GigSim) | 30 min | Simulator; matches its job cadence |
| Scout (Upwork live) | **240 min** | Four reads a day per saved search is what a careful human does; well under any limit; never looks like scraping. One `find_jobs` call per saved search per run, at most `scheduler.max_jobs_per_run` new jobs analysed. |
| Event sync | 10 min | One `list_events` + one `list_threads` call per user |
| Retry degraded | 15 min | Re-runs `degraded_queued` threads from their checkpoint; stops at the first failure |

The Marketplace server also rate-limits per user at 60 req/min (GigSim allows 120), waits on
`Retry-After` for 429s and backs off on 5xx.

## Viva drills

* **Kill the marketplace server**: `docker compose stop mcp-marketplace` (or `gigsim`). The UI shows
  "Marketplace unavailable" (`DegradedBanner` in `apps/web/src/components/Shell.tsx`, fed by
  `/api/health/marketplace`). New runs end in `degraded_queued` (`agent/nodes/base.py`); restart the
  service and `retry_queued` (`worker/tasks.py`) resumes them.
* **Crash after approval**: approve in the UI, `docker compose kill worker` before the submit lands,
  `docker compose start worker`. The resume job replays `submit` with the same idempotency key; the
  ledger returns the first result. Check `SELECT * FROM mcp_audit_log WHERE tool='submit_proposal'`.
* **Replay any job**: Agent runs → a run → Checkpoints → "Replay from here".
* **Switch to live mode**: `MARKETPLACE_MODE=upwork`. Only the backend inside the Marketplace MCP
  server changes (`mcp_servers/marketplace/server.py::backend`). Nothing in `agent/` changes.
* **Platform policy update**: `GIGSIM_POLICY_VERSION=v2` (see docs/CHANGE_REQUEST.md).

## Secrets

Only from the environment. `TOKEN_ENC_KEY` encrypts OAuth tokens (Fernet); `SESSION_SECRET` signs
sessions; `MCP_TOKEN` is the service credential between the API/worker and MCP servers. Production
(`GIGBID_ENV=prod`) refuses to start without them. Logs and traces pass through `mask_pii`.

## Budgets

Declared in `agent/config.yaml` → `budgets.declared`; measured in `evals/results/decisions.json` and
shown on the Analytics screen. Per-thread hard limits: 40 steps, 60k tokens, then `needs_attention`.
