"""Human-in-the-loop (C5): dry-run preview, interrupt for approval, edits, exactly-once submit."""
from __future__ import annotations

import hashlib

from langgraph.config import get_config
from langgraph.runtime import Runtime
from langgraph.types import interrupt

from agent.context import Deps
from agent.handoffs import ApprovalResponse, ProposalDraft
from agent.memory import store as memory
from agent.nodes.base import node
from agent.nodes.drafting import compliance_check, enforce, verify_draft


def thread_id() -> str:
    return get_config()["configurable"]["thread_id"]


def idem_key(draft: dict) -> str:
    h = hashlib.sha256((draft["cover_letter"] + "|" + "|".join(draft.get("screening_answers", []))).encode()).hexdigest()[:12]
    return f"{thread_id()}:v{draft['version']}:{h}"


@node("preview")
async def preview(state, runtime: Runtime[Deps]):
    d = state["draft"]
    p = await runtime.context.port.create_proposal_draft(
        "submitter", job_id=state["job_id"], cover_letter=d["cover_letter"], bid_amount=state["price"]["amount"],
        screening_answers=d.get("screening_answers", []), idempotency_key=idem_key(d),
        approval_id="pending", dry_run=True)
    return {"preview": p, "status": "awaiting_approval"}


@node("approval")
async def approval(state, runtime: Runtime[Deps]):
    a = state["analyses"]
    payload = {
        "kind": "proposal", "job": {k: state["job"].get(k) for k in ("id", "title", "budget", "connects_cost", "skills")},
        "draft": state["draft"], "evidence": state["draft"].get("evidence", []),
        "claims": state["draft"].get("claims", []), "verification": state.get("verification"),
        "risk": a.get("risk"), "fit": a.get("fit"), "price": state.get("price"), "decision": state.get("decision"),
        "critiques": state.get("critiques", []), "compliance": state.get("compliance"), "preview": state.get("preview"),
        "blocked": not (state.get("compliance") or {}).get("allowed", True),
    }
    resp = ApprovalResponse(**interrupt(payload))
    if resp.action == "approve" and payload["blocked"]:
        resp = resp.model_copy(update={"action": "reject", "reason": "approval refused: compliance blocked this draft; "
                                                                     "edit it to resolve the issue"})
        return {"approvals": [resp.model_dump()], "status": "awaiting_approval_blocked"}
    status = {"approve": "submitting", "edit": "editing", "reject": "rejected"}[resp.action]
    out = {"approvals": [resp.model_dump()], "status": status}
    if resp.action == "reject":
        out["attention_reason"] = resp.reason or "rejected by user"
    return out


def after_approval(state) -> str:
    return {"submitting": "submit", "editing": "apply_edit", "awaiting_approval_blocked": "approval"}.get(
        state.get("status"), "end")


@node("apply_edit")
async def apply_edit(state, runtime: Runtime[Deps]):
    """User edits are diffed, saved for style memory, and re-checked by Compliance and verification."""
    resp = state["approvals"][-1]
    old = ProposalDraft(**state["draft"])
    new = old.model_copy(update={"cover_letter": resp["edited_text"] or old.cover_letter,
                                 "screening_answers": resp.get("edited_answers") or old.screening_answers,
                                 "version": len(state.get("drafts") or []) + 1, "author": "user"})
    learned = await memory.record_edit(runtime.store, runtime.context.user_id, old.cover_letter, new.cover_letter,
                                       state["job_id"]) if runtime.store is not None else {}
    checked, report, usages = await verify_draft(new.model_copy(update={"cover_letter": new.cover_letter}), use_llm=False)
    # user text is theirs: we flag unsupported claims instead of silently deleting them
    flagged = new.model_copy(update={"claims": checked.claims,
                                     "unsupported_after_verification": report["unsupported_before"]})
    max_chars = int((state.get("policy") or {}).get("max_proposal_chars", 5000))
    v, u2 = await compliance_check(flagged.cover_letter, max_chars)
    flagged = flagged.model_copy(update={"cover_letter": v.cleaned_text,
                                         "screening_answers": [enforce(x).cleaned_text for x in flagged.screening_answers]})
    return {"draft": flagged.model_dump(), "drafts": [flagged.model_dump()], "compliance": v.model_dump(),
            "verification": {**report, "user_edit": True, "learned": learned}, "status": "preview",
            "usage": usages + u2}


@node("submit")
async def submit(state, runtime: Runtime[Deps]):
    """Creates the draft and spends Connects. Both calls reuse one idempotency key derived from the
    thread and the approved draft, so a crash-and-resume replays rather than repeats them."""
    port = runtime.context.port
    d, appr = state["draft"], state["approvals"][-1]
    key = idem_key(d)
    created = await port.create_proposal_draft(
        "submitter", job_id=state["job_id"], cover_letter=d["cover_letter"], bid_amount=state["price"]["amount"],
        screening_answers=d.get("screening_answers", []), idempotency_key=key, approval_id=appr["approval_id"])
    approved = appr.get("approved_connects")
    if approved is None:
        approved = state["preview"]["connects_cost"]
    res = await port.submit_proposal("submitter", proposal_id=created["proposal_id"], expected_connects=int(approved),
                                     idempotency_key=key, approval_id=appr["approval_id"])
    status = "confirm_on_marketplace" if res["status"] == "confirm_on_marketplace" else "submitted"
    return {"submission": {**res, "proposal_id": created["proposal_id"]}, "status": status}
