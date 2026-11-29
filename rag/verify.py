"""Claim splitting and grounding (B3).

A proposal is split into sentences; sentences that assert something about the freelancer's
past (experience, clients, results, skills) are claims. Each claim is graded against the
evidence it cites (or, if uncited, all retrieved evidence):

* supported: its key terms (skills, numbers, proper nouns, project words) are found in one
  evidence item, and every number it states appears verbatim in that item;
* partly supported: some key terms are found but not all;
* unsupported: nothing backs it, or it states a number no evidence contains.

Unsupported claims are removed before the Critic sees the draft. An optional LLM judge
(`judge`) can re-grade partly supported claims when a real model is configured.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel

from agent import settings
from rag.index.embed import STOP, tokenize
from rag.models import Evidence

Status = Literal["supported", "partial", "unsupported"]

CITE = re.compile(r"\s*\[(E\d+)\]")
SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'(\[])")
CLAIM_CUES = re.compile(
    r"(?i)\b(i|i've|i'm|my|we)\b.*\b(built|shipped|delivered|designed|developed|created|led|implemented|"
    r"cut|reduced|increased|improved|migrated|trained|deployed|automated|have|has|worked|years?|"
    r"experience|clients?|projects?|used|wrote|launched|integrated|handled|managed)\b|"
    r"\b(it|this|that|the (?:system|project|model|app|dashboard|pipeline))\b.*\b(cut|reduced|increased|improved|saved|"
    r"handled|served|processed)\b|\b\d+\s?(?:%|percent\b|years?\b|clients?\b|projects?\b|users\b|x\b)|\bfor (?:a|an|the)?\s?[A-Z][a-z]+ [A-Z][a-z]+")
NON_CLAIM = re.compile(r"(?i)^(you|your|happy to|let's|would you|could you|do you|are you|is there|looking forward|"
                       r"thanks|thank you|best|regards|my plan|my proposed|here is how|i propose|i suggest|next step)\b")
FORWARD = re.compile(r"(?i)\b(i would|i will|i'll|i'd|i can|i could|i plan|i propose|i suggest|we would|we will)\b")
NUM = re.compile(r"\d[\d,.]*\s?%?")
GENERIC_WORDS = set("project projects work worked system systems client clients team product similar experience "
                    "built shipped delivered designed developed using used years year also very strong good great "
                    "high quality".split())


class ClaimCheck(BaseModel):
    sentence: str
    status: Status
    score: float
    evidence_ids: list[str] = []
    missing: list[str] = []
    cited: list[str] = []


class VerificationReport(BaseModel):
    claims: list[ClaimCheck]
    n_claims: int
    unsupported_before: int
    partial: int
    unsupported_rate_before: float
    unsupported_after: int = 0
    text_after: str = ""


def split_sentences(text: str) -> list[str]:
    out = []
    for para in text.split("\n"):
        para = para.strip()
        if para:
            out += [s.strip() for s in SENT.split(para) if s.strip()]
    return out


def is_claim(sentence: str) -> bool:
    s = CITE.sub("", sentence).strip()
    if s.endswith("?") or NON_CLAIM.match(s) or FORWARD.search(s):
        return False
    return bool(CLAIM_CUES.search(s))


def key_terms(sentence: str) -> tuple[set[str], set[str]]:
    s = CITE.sub("", sentence)
    nums = {n.strip().rstrip(".,").replace(",", "") for n in NUM.findall(s) if len(n.strip()) > 1 or "%" in n}
    toks = {t for t in tokenize(s) if t not in STOP and t not in GENERIC_WORDS and len(t) > 2 and not t[0].isdigit()}
    return toks, nums


def _norm_nums(text: str) -> set[str]:
    return {n.strip().rstrip(".,").replace(",", "") for n in NUM.findall(text)}


def grade_claim(sentence: str, evidence: list[Evidence], index_texts: dict[str, str] | None = None) -> ClaimCheck:
    cfg = settings.get("verification")
    cited = CITE.findall(sentence)
    terms, nums = key_terms(sentence)
    pool = evidence
    if cited:
        sel = [evidence[int(c[1:]) - 1] for c in cited if 0 < int(c[1:]) <= len(evidence)]
        pool = sel or evidence
    best = ClaimCheck(sentence=sentence, status="unsupported", score=0.0, cited=cited, missing=sorted(terms | nums))
    for ev in pool:
        text = (index_texts or {}).get(ev.item_id, ev.snippet)
        etoks = set(tokenize(text)) | {s.lower() for s in ev.skills}
        hit = {t for t in terms if t in etoks}
        enums = _norm_nums(text)
        num_ok = nums <= enums
        cov = (len(hit) / len(terms)) if terms else (1.0 if nums and num_ok else 0.0)
        score = cov if num_ok else min(cov, cfg["partial_threshold"] - 0.01) if nums - enums else cov
        if score > best.score:
            missing = sorted((terms - hit) | (nums - enums))
            status: Status = ("supported" if score >= cfg["supported_threshold"] else
                              "partial" if score >= cfg["partial_threshold"] else "unsupported")
            best = ClaimCheck(sentence=sentence, status=status, score=round(score, 3), evidence_ids=[ev.item_id],
                              missing=missing, cited=cited)
    return best


def verify(text: str, evidence: list[Evidence], *, index_texts: dict[str, str] | None = None,
           judge: Callable[[str, list[Evidence]], Status] | None = None) -> VerificationReport:
    sents = split_sentences(text)
    checks = []
    for s in sents:
        if not is_claim(s):
            continue
        c = grade_claim(s, evidence, index_texts)
        if judge and c.status == "partial":
            c.status = judge(s, [e for e in evidence if e.item_id in c.evidence_ids] or evidence)
        checks.append(c)
    unsup = [c for c in checks if c.status == "unsupported"]
    bad = {c.sentence for c in unsup}
    kept = []
    for para in text.split("\n"):
        ps = [s for s in (SENT.split(para.strip()) if para.strip() else []) if s.strip() not in bad]
        kept.append(" ".join(ps))
    after = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()
    return VerificationReport(claims=checks, n_claims=len(checks), unsupported_before=len(unsup),
                              partial=sum(c.status == "partial" for c in checks),
                              unsupported_rate_before=round(len(unsup) / len(checks), 3) if checks else 0.0,
                              unsupported_after=0, text_after=after)
