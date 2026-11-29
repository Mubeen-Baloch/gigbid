"""Client Liaison: conversation graph nodes (read, classify, draft, approve, send)."""
from __future__ import annotations

import hashlib
import re

from langgraph.config import get_config
from langgraph.runtime import Runtime
from langgraph.types import interrupt

from agent import guardrails, llm
from agent.context import Deps
from agent.handoffs import ApprovalResponse, Intent, ReplyDraft
from agent.memory import store as memory
from agent.nodes.base import node
from agent.nodes.drafting import compliance_check

SCAM = re.compile(r"(?i)whats\s?app|telegram|crypto|wire transfer|outside (?:the )?platform|off[- ]platform|"
                  r"gift card|send .{0,20}(email|phone|number)|unpaid|free (?:test|sample)")


def baseline_intent(msg: str) -> Intent:
    inj = bool(guardrails.detect_injection(msg))
    m = msg.lower()
    if SCAM.search(msg):
        intent, conf = "scam_signal", 0.9
    elif re.search(r"(?i)\b(call|schedule|interview|meet|available|free to talk)\b", m):
        intent, conf = "interview_request", 0.8
    elif re.search(r"(?i)\b(rate|budget|price|cheaper|discount|lower|could you do \$?\d+)", m):
        intent, conf = "negotiation", 0.8
    elif "?" in m:
        intent, conf = "question", 0.7
    else:
        intent, conf = "other", 0.5
    return Intent(intent=intent, confidence=conf, injection_detected=inj, summary=msg[:140])


@node("load_thread")
async def load_thread(state, runtime: Runtime[Deps]):
    msgs = await runtime.context.port.list_messages("liaison", state["thread_id"])
    return {"messages": msgs, "status": "classifying"}


@node("classify")
async def classify(state, runtime: Runtime[Deps]):
    client_msgs = [m for m in state["messages"] if m["sender"] == "client"]
    last = client_msgs[-1]["body"] if client_msgs else ""
    base = baseline_intent(last)
    out, usage = await llm.call("intent", "intent", {"message": guardrails.fence(last)}, schema=Intent,
                                baseline=lambda: base)
    if base.intent == "scam_signal":
        out.intent = "scam_signal"
    out.injection_detected = out.injection_detected or base.injection_detected
    return {"intent": out.model_dump(), "status": "drafting", "usage": [usage]}


def baseline_reply(intent: str, slots: list[dict], floor: float, evidence: list[dict]) -> ReplyDraft:
    if intent == "scam_signal":
        body = ("Thanks for getting back to me. I keep all communication and payments on the platform, which "
                "protects us both. I'm happy to continue the conversation here.")
    elif intent == "interview_request":
        opts = "; ".join(s["start"][:16].replace("T", " ") for s in slots[:3])
        body = f"Thanks, I'd be glad to talk. I'm free at these times (my local time): {opts}. Which suits you?"
    elif intent == "negotiation":
        body = (f"Thanks for being upfront about the budget. My floor for this scope is ${floor:g}; if that is above "
                f"your budget, we could reduce the first milestone to the core features and add the rest later.")
    elif intent == "question" and evidence:
        e = evidence[0]
        body = (f"Good question. The closest work I've done is the {(e.get('title') or e['id']).replace('-', ' ')}, "
                f"and I'd take the same approach here. Happy to go through the details on a short call.")
    else:
        body = "Thanks for the message. Could you share a bit more detail so I can give you a precise answer?"
    return ReplyDraft(body=body, proposed_slots=slots[:3] if intent == "interview_request" else [], intent=intent)


@node("draft_reply")
async def draft_reply(state, runtime: Runtime[Deps]):
    gw, user = runtime.context.gateway, runtime.context.user_id
    intent = state["intent"]["intent"]
    slots: list[dict] = []
    if intent == "interview_request":
        slots = await gw.call("liaison", "free_slots", {"inp": {"user_id": user, "max_slots": 3}})
    last = next((m["body"] for m in reversed(state["messages"]) if m["sender"] == "client"), "")
    evidence = []
    if intent == "question":
        r = await gw.call("liaison", "search_evidence", {"requirement": guardrails.strip_injection(last)[:200], "k": 2,
                                                         "tenant": user})
        evidence = r["results"]
    floor = float(runtime.context.profile.get("hourly_floor", 25))
    rules = await memory.style_rules(runtime.store, user)
    base = baseline_reply(intent, slots, floor, evidence)
    thread = "\n".join(f"{m['sender']}: {m['body']}" for m in state["messages"][-6:])
    out, usage = await llm.call("liaison", "liaison", {
        "intent": state["intent"], "floor": floor, "slots": slots, "evidence": evidence,
        "style_rules": [r["rule"] for r in rules], "thread": guardrails.fence(thread)}, schema=ReplyDraft,
        baseline=lambda: base)
    out.intent, out.proposed_slots = intent, base.proposed_slots
    v, u2 = await compliance_check(out.body, 5000)
    out.body = v.cleaned_text
    return {"reply": out.model_dump(), "slots": slots, "compliance": v.model_dump(), "status": "preview",
            "usage": [usage, *u2]}


def msg_key(state, body: str) -> str:
    tid = get_config()["configurable"]["thread_id"]
    return f"{tid}:{len(state.get('messages', []))}:{hashlib.sha256(body.encode()).hexdigest()[:10]}"


@node("reply_preview")
async def reply_preview(state, runtime: Runtime[Deps]):
    body = state["reply"]["body"]
    p = await runtime.context.port.send_message("submitter", thread_id=state["thread_id"], body=body,
                                                idempotency_key=msg_key(state, body), approval_id="pending", dry_run=True)
    return {"preview": p, "status": "awaiting_approval"}


@node("reply_approval")
async def reply_approval(state, runtime: Runtime[Deps]):
    payload = {"kind": "message", "thread_id": state["thread_id"], "messages": state["messages"][-6:],
               "intent": state["intent"], "reply": state["reply"], "slots": state.get("slots", []),
               "compliance": state.get("compliance"), "preview": state.get("preview"),
               "blocked": not (state.get("compliance") or {}).get("allowed", True)}
    resp = ApprovalResponse(**interrupt(payload))
    if resp.action == "edit":
        v, _ = await compliance_check(resp.edited_text or "", 5000)
        await memory.record_edit(runtime.store, runtime.context.user_id, state["reply"]["body"], resp.edited_text or "",
                                 state["thread_id"]) if runtime.store is not None else None
        return {"approvals": [resp.model_dump()], "reply": {**state["reply"], "body": v.cleaned_text},
                "compliance": v.model_dump(), "status": "preview"}
    if resp.action == "reject":
        return {"approvals": [resp.model_dump()], "status": "rejected", "attention_reason": resp.reason or "rejected"}
    if payload["blocked"]:
        return {"approvals": [resp.model_dump()], "status": "preview"}
    return {"approvals": [resp.model_dump()], "status": "sending"}


def after_reply_approval(state) -> str:
    return {"sending": "send", "preview": "reply_preview"}.get(state.get("status"), "end")


@node("send")
async def send(state, runtime: Runtime[Deps]):
    appr = state["approvals"][-1]
    body = state["reply"]["body"]
    res = await runtime.context.port.send_message("submitter", thread_id=state["thread_id"], body=body,
                                                  idempotency_key=msg_key(state, body), approval_id=appr["approval_id"])
    hold = None
    if appr.get("slot"):
        s = appr["slot"]
        hold = await runtime.context.gateway.call("liaison", "create_interview_hold", {"inp": {
            "user_id": runtime.context.user_id, "start": s["start"], "end": s["end"],
            "title": f"Interview ({state['thread_id']})", "idempotency_key": msg_key(state, body) + ":hold"}})
    return {"sent": {**res, "hold": hold}, "status": "sent" if res["status"] != "confirm_on_marketplace" else
            "confirm_on_marketplace"}
