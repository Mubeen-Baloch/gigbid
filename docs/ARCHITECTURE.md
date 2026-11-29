# Architecture

```
            ┌──────────────── Web (React + TS, generated client) ────────────────┐
            │ inbox · job detail · proposal studio · pipeline · messages · runs  │
            └──────────────┬───────────────────────────────────▲────────────────┘
                     REST  │                              SSE  │ (run_events)
            ┌──────────────▼───────────────────────────────────┴────────────────┐
            │ FastAPI  (auth, tenancy, approvals resume interrupted threads)    │
            └──────┬────────────────────────────────────────────────┬───────────┘
                   │ enqueue (Arq on Redis)                         │ read checkpoints
            ┌──────▼──────────────┐   LangGraph Postgres checkpointer + store
            │ Worker: scout cron, │◀─────────────────────────────────────────────┐
            │ bid / conversation  │                                              │
            │ graphs, event sync  │── MultiServerMCPClient (per-agent allowlists)┤
            └──────┬──────────────┘                                              │
     Streamable HTTP + bearer token, trace id header                             │
   ┌───────────────┼────────────────────┬──────────────────┬─────────────────┐   │
   ▼               ▼                    ▼                  ▼                 ▼   │
Portfolio MCP  Marketplace MCP       Workspace MCP     Upwork MCP        GitHub MCP
(read; RAG)    (port: read+write,    (slots, holds,    (official,        (third party,
 Qdrant+BM25)   idempotency, dry_run, email drafts)     OAuth 2.1)        repo ingestion)
               audit log, rate limit)
                 │ adapter by config
          ┌──────┴───────┐
          ▼              ▼
       GigSim        Upwork live (same tools, drafts only)
```

## The two graphs (rendered from code: `make graphs` → `docs/images/*.mmd`)

**Bid graph** (one thread per job, `agent/graphs/bid_graph.py`):
`intake → {analyst ‖ risk ‖ matcher} → decide → pricing → writer → verifier → critic ⟲(≤2) → compliance → preview → approval ⏸ → submit`.
`approval` uses `interrupt()`; approve → `submit`, edit → `apply_edit → preview → approval`, reject → end.

**Conversation graph** (one thread per client conversation): `load_thread → classify → draft_reply → reply_preview → reply_approval ⏸ → send`.

## Why each agent exists

| Agent | Why it is separate | Model tier |
|---|---|---|
| Scout | Scheduled, cheap, deterministic de-duplication (content hash catches reposts with new ids) | none / small |
| Job Analyst | Structured `JobSpec` is the contract every later step reads; isolates untrusted text | small |
| Risk Assessor | Scam/injection checks must not be skippable by a persuasive post; deterministic high-severity flags can't be cleared by the model | small |
| Fit Matcher | One retrieval per requirement produces the requirement→evidence matrix the UI shows and the Writer cites | small |
| Decision (rules) | Bid/watch/skip is policy, so it is config-driven code, not a prompt | none |
| Pricing Strategist | Market stats + floor + Connects expected value is arithmetic; the model only writes rationale | small |
| Proposal Writer | The only creative step; gets the strongest model | large |
| Claim verifier | Removes unsupported claims before the Critic sees the draft (R5) | small, for partial claims |
| Critic | Independent rubric with a hard loop limit of 2 | large |
| Compliance Guard | Deterministic policy pack on every outgoing text, including user edits | small |
| Client Liaison | Separate graph: different cadence, state and approvals | large |

## State, trace and memory are kept apart (C2)

* **State** (`agent/state.py`): typed `BidState` / `ConversationState`; parallel branches write disjoint keys of `analyses` through a merge reducer; counters (`steps`, `tokens`) and lists (`usage`, `drafts`, `critiques`, `approvals`) use `operator.add`.
* **Execution trace** (`agent/trace.py`): every node start/end and tool call (name, masked args, result, latency) goes to `run_events` and OpenTelemetry spans (Phoenix), never into state.
* **Long-term memory** (`agent/memory/`): LangGraph store. Only `promotion_rules.py` writes `("style", user)` and `("outcome", user)`.

## Durability and exactly-once

The checkpointer persists every super-step. A pending approval is just a checkpoint with an
interrupt, so restarts and refreshes never lose it. `submit` derives one idempotency key from
`thread_id + draft version + content hash`; the Marketplace server's ledger and GigSim both
replay the first result for a key. Killing the API or worker anywhere between approval and
submit and then resuming (or replaying from any checkpoint) submits exactly once
(`tests/integration/test_bid_graph.py::test_approve_submits_exactly_once_after_crash`).

## Degraded mode

`ToolGateway` retries with jittered backoff inside a timeout, then raises `ServerUnavailable`.
The node wrapper turns that into `status=degraded_queued`; the worker's `retry_queued` cron
re-runs those threads from their last checkpoint; the UI polls `/api/health/marketplace` and
shows the banner.

## Deployment shapes

* `docker compose up`: every service separately (Postgres, Redis, Qdrant, Ollama, Phoenix, GigSim, 3 MCP servers, API, worker, web).
* `infra/docker/single.Dockerfile`: one container for free hosts (API serves the web build; MCP servers and GigSim run in-process; open profile through Groq).
