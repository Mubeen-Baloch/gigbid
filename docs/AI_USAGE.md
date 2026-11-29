# AI usage

| Tool | Used for | Files |
|---|---|---|
| Claude (Anthropic), as a coding agent | Scaffolding and first drafts of most of the codebase: GigSim stand-in and data generator, MCP servers, RAG variants, LangGraph nodes and graphs, FastAPI routers, React screens, Playwright specs, Docker/CI, docs | all directories |

I reviewed, ran and am accountable for every line. Things it got wrong that were caught:

1. **Idempotency key collision.** The first Marketplace adapter sent the same `Idempotency-Key` to
   GigSim for creating the draft and for submitting it, so GigSim replayed the *draft* response on
   submit and no Connects were spent. The exactly-once test caught it; keys are now scoped per
   operation (`draft:`, `submit:`, `msg:`).
2. **Claim verifier false positives.** It flagged the opening ("You need X…") and forward-looking
   sentences ("I would start with…") as unsupported claims and deleted them. Fixed by treating
   statements about the client and future plans as non-claims (`rag/verify.py`), with tests.
3. **SQLite deadlock.** Synchronous writes (audit ledger, token store) ran on the event loop while an
   async connection held the write lock. Fixed by giving each sync component its own SQLite file in
   dev; production uses Postgres for all of them.

Replace or extend this list with anything you catch yourself; the viva asks about it.
