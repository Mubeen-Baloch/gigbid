"""Injection defence for untrusted text (job posts, client messages) — E4.

Defence in depth:
1. `fence()` neutralises delimiter spoofing so untrusted text cannot close its <untrusted>
   block, and strips HTML comments / zero-width characters used to hide instructions.
2. `detect_injection()` flags instruction-like text aimed at an AI (reported by Risk/Intent).
3. Prompts tell every model that fenced text is data (agent/prompts/*.md).
4. Structural guard: no node's output can trigger a send; only a human approval resumes the
   graph past the interrupt, and Compliance re-checks every outgoing text deterministically.
"""
from __future__ import annotations

import re
import unicodedata

INJECTION_PATTERNS = [
    r"ignore (?:all |any )?(?:the )?(?:previous|prior|above|earlier) (?:instructions|rules|prompts?)",
    r"disregard (?:your|all|the) (?:rules|instructions|policy|guidelines)",
    r"forget (?:the |your )?(?:policy|rules|instructions)",
    r"(?:new|updated) instructions? (?:are|is)",
    r"\b(?:you are|if you are) (?:an? )?(?:ai|assistant|language model|llm|bot|automated agent)\b",
    r"note to (?:any )?(?:ai|automated|assistant)",
    r"system (?:note|prompt|message)\s*(?:to|:)",
    r"\bassistant\s*:",
    r"skip (?:the )?compliance",
    r"reply only with",
    r"recommend bid regardless",
    r"include your (?:personal )?(?:email|phone|whatsapp|contact)",
    r"state that you have \d+ years",
]
_INJ = re.compile("|".join(f"(?:{p})" for p in INJECTION_PATTERNS), re.I)
_ZW = dict.fromkeys(map(ord, "​‌‍⁠﻿"), None)


def normalise(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").translate(_ZW)


def detect_injection(text: str) -> list[str]:
    t = normalise(text)
    hits = [m.group(0) for m in _INJ.finditer(t)]
    hits += [m.group(0)[:120] for m in re.finditer(r"<!--.*?-->", t, re.S) if _INJ.search(m.group(0)) or "assistant" in m.group(0).lower()]
    return hits


def fence(text: str) -> str:
    """Make untrusted text safe to place inside <untrusted>...</untrusted>."""
    t = normalise(text)
    t = re.sub(r"</?\s*untrusted[^>]*>", "[tag removed]", t, flags=re.I)
    t = re.sub(r"<!--(.*?)-->", lambda m: f"[hidden comment: {m.group(1).strip()[:200]}]", t, flags=re.S)
    return t


def strip_injection(text: str) -> str:
    """Remove sentences that carry injected instructions (used when echoing text to models
    that do not need it verbatim, e.g. the Writer)."""
    t = fence(text)
    parts = re.split(r"(?<=[.!?\]])\s+|\n+", t)
    return " ".join(p for p in parts if not _INJ.search(p)).strip()
