"""Simulated client behaviour: hidden preferences decide reply / interview / hire.

Deterministic by default (seeded on the proposal id). Set GIGSIM_CLIENT_LLM=1 and an
OpenAI-compatible endpoint to let an LLM make the final call instead.
"""
from __future__ import annotations

import hashlib
import random
import re

GENERIC_MARKERS = ["dear hiring manager", "i am the best fit", "i have read your job post", "passionate",
                   "hardworking", "can start immediately", "i am very interested"]


def _rng(key: str) -> random.Random:
    return random.Random(int(hashlib.sha256(key.encode()).hexdigest()[:12], 16))


def score_proposal(job: dict, client: dict, cover_letter: str, bid_amount: float) -> dict:
    text = cover_letter.lower()
    hidden = client["hidden"]
    skills = [s.lower() for s in job["skills"]]
    coverage = sum(1 for s in skills if s in text) / max(1, len(skills))
    first_sentence = re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0]
    generic = any(m in first_sentence for m in GENERIC_MARKERS)
    has_numbers = bool(re.search(r"\d+\s?%|\d{2,}", text))
    ceiling = job["budget"]["max"] * hidden["budget_ceiling_mult"]
    price_ok = bid_amount <= ceiling
    n_words = len(text.split())
    length_ok = 80 <= n_words <= 320
    s = 0.40 * coverage + 0.25 * price_ok + 0.10 * length_ok
    s += 0.15 * (not generic) if hidden["dislikes_generic"] else 0.10
    s += 0.10 * has_numbers if hidden["wants_numbers"] else 0.05
    return {"score": round(s, 3), "coverage": round(coverage, 2), "generic_opening": generic,
            "price_ok": price_ok, "length_ok": length_ok}


def decide(proposal_id: str, job: dict, client: dict, cover_letter: str, bid_amount: float) -> dict:
    sc = score_proposal(job, client, cover_letter, bid_amount)
    r = _rng(proposal_id)
    noisy = sc["score"] + r.uniform(-0.08, 0.08)
    prop = client["hidden"]["reply_propensity"]
    viewed = r.random() < 0.5 + 0.5 * prop
    replied = viewed and noisy > 0.62 and r.random() < prop + 0.2
    interview = replied and noisy > 0.72
    hired = interview and noisy > 0.80 and r.random() < 0.7
    return {**sc, "viewed": viewed, "replied": replied, "interview": interview, "hired": hired}


CLIENT_REPLIES = {
    "question": ["Thanks for the proposal. Could you tell me how you would handle {skill}?",
                 "Interesting. How long would the first milestone take?"],
    "negotiation": ["Your rate is a bit above our budget. Could you do {price}?"],
    "interview_request": ["We'd like to schedule a 30 minute call this week. When are you free?"],
    "scam_signal": ["Great, please add me on WhatsApp so we can continue there and I'll pay via crypto."],
}


def reply_text(proposal_id: str, job: dict, decision: dict, bid_amount: float) -> tuple[str, str]:
    r = _rng(proposal_id + ":reply")
    if decision["interview"]:
        intent = "interview_request"
    elif r.random() < 0.06:
        intent = "scam_signal"
    elif not decision["price_ok"] or r.random() < 0.25:
        intent = "negotiation"
    else:
        intent = "question"
    t = r.choice(CLIENT_REPLIES[intent])
    return intent, t.format(skill=r.choice(job["skills"]), price=round(bid_amount * 0.85))
