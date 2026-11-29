"""Node wrapper: budgets, retries, degraded mode, dead letter and trace events (C4, C7)."""
from __future__ import annotations

import asyncio
import functools
import time
from collections.abc import Awaitable, Callable

from langgraph.errors import GraphInterrupt

from agent import settings, trace
from agent.mcp_client import ServerUnavailable, ToolNotAllowed
from agent.state import TERMINAL

NodeFn = Callable[..., Awaitable[dict]]


def over_budget(state: dict) -> str | None:
    b = settings.get("budgets")
    if state.get("steps", 0) >= b["max_steps_per_thread"]:
        return f"step budget exceeded ({state.get('steps')}/{b['max_steps_per_thread']})"
    if state.get("tokens", 0) >= b["max_tokens_per_thread"]:
        return f"token budget exceeded ({state.get('tokens')}/{b['max_tokens_per_thread']})"
    return None


def node(name: str, *, retries: int = 1, skip_when_terminal: bool = True):
    def deco(fn: NodeFn) -> NodeFn:
        @functools.wraps(fn)
        async def wrapper(state, runtime):
            if skip_when_terminal and state.get("status") in TERMINAL:
                return {}
            if reason := over_budget(state):
                trace.emit("node", node=name, event="budget", reason=reason)
                return {"status": "needs_attention", "attention_reason": reason}
            t0 = time.perf_counter()
            trace.emit("node", node=name, event="start")
            err = None
            for attempt in range(retries + 1):
                try:
                    out = await fn(state, runtime) or {}
                    break
                except GraphInterrupt:
                    raise
                except ServerUnavailable as e:
                    trace.emit("node", node=name, event="degraded", error=str(e))
                    return {"status": "degraded_queued", "attention_reason": str(e), "steps": 1,
                            "errors": [{"node": name, "kind": "unavailable", "error": str(e)[:500], "ts": time.time()}]}
                except ToolNotAllowed:
                    raise
                except Exception as e:  # noqa: BLE001
                    err = e
                    if attempt < retries:
                        await asyncio.sleep(0.2 * (attempt + 1))
            else:
                trace.emit("node", node=name, event="dead_letter", error=repr(err))
                return {"status": "dead_letter", "attention_reason": f"{name} failed: {err!r}"[:500], "steps": 1,
                        "errors": [{"node": name, "kind": "exception", "error": repr(err)[:1000], "ts": time.time()}]}
            usage = out.get("usage", [])
            out["steps"] = out.get("steps", 0) + 1
            out["tokens"] = out.get("tokens", 0) + sum(u.get("input_tokens", 0) + u.get("output_tokens", 0) for u in usage)
            trace.emit("node", node=name, event="end", latency_s=round(time.perf_counter() - t0, 4),
                       keys=sorted(k for k in out if k not in {"steps", "tokens"}), usage=usage)
            return out
        wrapper.__gigbid_node__ = name
        return wrapper
    return deco
