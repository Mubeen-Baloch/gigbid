"""Execution-trace sink: every tool call and node event, kept out of graph state (C2).

The run executor installs a sink per thread (writes run_events rows and feeds the live
stream). Everything emitted is PII-masked first.
"""
from __future__ import annotations

import contextvars
import time
from collections.abc import Callable

from agent.observability import current_trace_id, mask_pii

_sink: contextvars.ContextVar[Callable[[dict], None] | None] = contextvars.ContextVar("trace_sink", default=None)


def set_sink(fn: Callable[[dict], None] | None) -> contextvars.Token:
    return _sink.set(fn)


def reset_sink(token: contextvars.Token) -> None:
    _sink.reset(token)


def emit(kind: str, **data) -> None:
    fn = _sink.get()
    if fn is None:
        return
    try:
        fn({"kind": kind, "ts": time.time(), "trace_id": current_trace_id(), **mask_pii(data)})
    except Exception:  # noqa: BLE001 - tracing must never break a run
        pass
