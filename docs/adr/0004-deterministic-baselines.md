# 4. Every LLM node has a deterministic baseline
Status: accepted

Each node calls `llm.call(node, prompt, vars, schema=..., baseline=...)`. The `fake` profile goes
straight to the baseline; real profiles fall back to it only after the primary and fallback models
fail (recorded as `fallback: baseline` in usage). This makes tests, CI and offline demos run with no
API, and keeps the system working through provider outages. Deterministic safety checks (scam flags,
policy pack, claim verification) run on every profile; models can add to them but never clear them.
