"""Proposal studio: the pending draft, paragraph regeneration and the approval decision."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException

from agent import llm
from agent import runner as R
from agent.handoffs import EvidenceRef
from apps.api import db
from apps.api.auth.security import current_user
from apps.api.schemas.models import AcceptedOut, DecisionIn, ParagraphIn, ParagraphOut
from apps.api.services import services

router = APIRouter(prefix="/proposals", tags=["proposals"])


def paragraphs(text: str) -> list[str]:
    parts = [p.strip() for p in text.split("\n\n") if p.strip()]
    if len(parts) > 1:
        return parts
    sents = re.split(r"(?<=[.!?])\s+", text.strip())
    return [" ".join(sents[i:i + 2]) for i in range(0, len(sents), 2)]


@router.get("/{job_id}", response_model=dict)
async def get_pending(job_id: str, user: db.User = Depends(current_user)):
    snap = await services.runner.snapshot("bid", R.bid_thread(user.id, job_id))
    if not snap["interrupt"]:
        raise HTTPException(404, "no proposal awaiting approval for this job")
    p = snap["interrupt"]
    return {**p, "paragraphs": paragraphs(p["draft"]["cover_letter"]), "thread_id": snap["thread_id"]}


@router.post("/{job_id}/decision", response_model=AcceptedOut)
async def decide(job_id: str, body: DecisionIn, user: db.User = Depends(current_user)):
    tid = R.bid_thread(user.id, job_id)
    snap = await services.runner.snapshot("bid", tid)
    if not snap["interrupt"]:
        raise HTTPException(409, "this proposal is not waiting for approval (already decided?)")
    if body.action == "edit" and not (body.edited_text or "").strip():
        raise HTTPException(422, "edited_text is required for an edit")
    if body.action == "reject" and not (body.reason or "").strip():
        raise HTTPException(422, "please give a reason when rejecting")
    await services.enqueue("resume_thread", user.id, "bid", tid, body.model_dump(exclude_none=True))
    return AcceptedOut(thread_id=tid, status="resuming")


@router.post("/{job_id}/regenerate", response_model=ParagraphOut)
async def regenerate_paragraph(job_id: str, body: ParagraphIn, user: db.User = Depends(current_user)):
    """Suggest a new version of one paragraph; the user places it in the editor and approves as an edit."""
    snap = await services.runner.snapshot("bid", R.bid_thread(user.id, job_id))
    if not snap["interrupt"]:
        raise HTTPException(404, "no pending draft")
    ev = [EvidenceRef(**e) for e in snap["interrupt"]["draft"].get("evidence", [])]
    current = body.text

    def base() -> str:
        # deterministic alternative: re-state the paragraph around the next unused evidence item
        cited = set(re.findall(r"\[E(\d+)\]", current))
        alt = next((i for i, _ in enumerate(ev, 1) if str(i) not in cited), None)
        if alt is None:
            return current
        e = ev[alt - 1]
        return f"Relevant past work: {(e.title or e.id).replace('-', ' ')} [E{alt}]."
    text, _ = await llm.call("writer", "writer", {"job_spec": "", "evidence": "\n".join(
        f"[E{i}] {e.snippet[:300]}" for i, e in enumerate(ev, 1)), "revision_notes":
        f"Rewrite ONLY this paragraph, keeping citations valid:\n{current}", "style_rules": "", "outcome_hints": "",
        "max_chars": 1500, "job_text": ""}, baseline=base)
    return ParagraphOut(index=body.index, text=text if isinstance(text, str) else base())
