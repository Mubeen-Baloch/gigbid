"""Typed graph state with reducers (C2).

Three things are kept apart:
* State (this file): what one job or conversation needs right now. Hand-off objects are
  stored as dicts (JSON-serialisable for the Postgres checkpointer) and validated with the
  Pydantic models in handoffs.py at every node boundary.
* Execution trace: every tool call (name, args, result, latency) goes to the run-event log
  and OpenTelemetry spans via `agent.trace`, never into state.
* Long-term memory: promoted knowledge only, in the LangGraph store (agent/memory).
"""
from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict

TERMINAL = {"skipped", "watch", "submitted", "rejected", "needs_attention", "dead_letter", "degraded_queued",
            "sent", "confirm_on_marketplace"}


def merge_dicts(a: dict | None, b: dict | None) -> dict:
    return {**(a or {}), **(b or {})}


def last(a: Any, b: Any) -> Any:
    return b if b is not None else a


class BidState(TypedDict, total=False):
    user_id: str
    job_id: str
    force_bid: bool                     # user chose "draft anyway" on a skipped job
    job: dict                           # marketplace Job (untrusted text inside)
    # parallel branch outputs: each branch owns one key; reducers keep concurrent writes safe
    analyses: Annotated[dict, merge_dicts]      # {"job_spec": JobSpec, "risk": RiskReport, "fit": FitReport}
    evidence: Annotated[list[dict], operator.add]
    decision: dict                      # BidDecision
    price: dict                         # PriceQuote
    policy: dict                        # active platform policy (from get_policy + config)
    draft: dict                         # current ProposalDraft
    drafts: Annotated[list[dict], operator.add]   # every version, for diffing and replay
    verification: dict
    critiques: Annotated[list[dict], operator.add]
    revision: int
    compliance: dict                    # ComplianceVerdict
    preview: dict                       # dry_run result shown on the approval screen
    approvals: Annotated[list[dict], operator.add]
    submission: dict
    status: str
    attention_reason: str
    steps: Annotated[int, operator.add]
    tokens: Annotated[int, operator.add]
    usage: Annotated[list[dict], operator.add]
    errors: Annotated[list[dict], operator.add]


class ConversationState(TypedDict, total=False):
    user_id: str
    thread_id: str
    job_id: str | None
    messages: list[dict]                # marketplace messages (client text untrusted)
    intent: dict                        # Intent
    slots: list[dict]
    reply: dict                         # ReplyDraft
    compliance: dict
    preview: dict
    approvals: Annotated[list[dict], operator.add]
    sent: dict
    status: str
    attention_reason: str
    steps: Annotated[int, operator.add]
    tokens: Annotated[int, operator.add]
    usage: Annotated[list[dict], operator.add]
    errors: Annotated[list[dict], operator.add]
