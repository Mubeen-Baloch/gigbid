"""Explicit promotion rules: the only way anything enters long-term memory (R7).

STYLE memory (learned from the user's edits to drafts)
  Rule `style.support`: an edit pattern becomes a style rule when it appears in at least
  `memory.style.min_support` of the user's last `memory.style.window` edits. Patterns are
  detected by `edit_patterns()` (pure diff analysis); one-off edits never become rules.

OUTCOME memory (what won or got replies, per job category)
  Rule `outcome.min_samples`: a category's reply/hire rates and winning traits are promoted
  only once it has `memory.outcome.min_samples` decided proposals. The input is outcome
  records the API derives from marketplace events, never raw tool output.
"""
from __future__ import annotations

import difflib
import re
from collections import Counter

from agent import settings

BANNED_CANDIDATES = ["passionate", "hardworking", "dear hiring manager", "i am the best", "rockstar", "ninja",
                     "guru", "synergy", "cutting-edge", "world-class", "highly skilled", "expert"]


def _sents(t: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", t.strip()) if s.strip()]


def edit_patterns(before: str, after: str) -> list[dict]:
    """Detect generalisable patterns in one edit. Returns [{id, rule}] (deduplicated)."""
    pats: list[dict] = []
    b, a = _sents(before), _sents(after)
    if b and a and b[0] not in a and b[1:2] and a[0] == b[1]:
        pats.append({"id": "cut_first_sentence", "rule": "Cut the first sentence of the draft; start with the second."})
    elif b and a and b[0] not in after:
        pats.append({"id": "rewrite_opening", "rule": "Open with a sentence about the client's problem, not a greeting."})
    bl, al = before.lower(), after.lower()
    for w in BANNED_CANDIDATES:
        if w in bl and w not in al:
            pats.append({"id": f"avoid:{w}", "rule": f'Never say "{w}".'})
    removed = [w for w in re.findall(r"[a-z']+", bl) if bl.count(w) > al.count(w)]
    for w, _ in Counter(removed).most_common(3):
        if len(w) > 6 and w not in {p["id"].split(":", 1)[-1] for p in pats}:
            pats.append({"id": f"avoid:{w}", "rule": f'Avoid the word "{w}".'})
    nb, na = len(before.split()), len(after.split())
    if nb and na < 0.8 * nb:
        pats.append({"id": "shorter", "rule": f"Keep cover letters short (about {round(na / 10) * 10} words)."})
    if before.count("!") > after.count("!"):
        pats.append({"id": "no_exclamations", "rule": "Do not use exclamation marks."})
    if re.search(r"(?m)^\s*[-*] ", after) and not re.search(r"(?m)^\s*[-*] ", before):
        pats.append({"id": "use_bullets", "rule": "Use a short bullet list for the plan."})
    seen, out = set(), []
    for p in pats:
        if p["id"] not in seen:
            seen.add(p["id"])
            out.append(p)
    return out


def diff(before: str, after: str) -> str:
    return "\n".join(difflib.unified_diff(before.splitlines(), after.splitlines(), "draft", "edited", lineterm=""))


def promote_style(recent_edits: list[dict]) -> list[dict]:
    """recent_edits: newest last, each {patterns: [{id, rule}]}. Returns rules to promote."""
    cfg = settings.get("memory.style")
    window = recent_edits[-cfg["window"]:]
    counts: Counter = Counter(p["id"] for e in window for p in e.get("patterns", []))
    rules = {p["id"]: p["rule"] for e in window for p in e.get("patterns", [])}
    return [{"id": pid, "rule": rules[pid], "support": n, "window": len(window), "promotion_rule": "style.support"}
            for pid, n in counts.items() if n >= cfg["min_support"]]


def promote_outcomes(records: list[dict]) -> dict[str, dict]:
    """records: [{category, outcome: replied|interview|hired|lost|ignored, generic_opening, words, cited}]."""
    cfg = settings.get("memory.outcome")
    by_cat: dict[str, list[dict]] = {}
    for r in records:
        by_cat.setdefault(r["category"], []).append(r)
    out = {}
    for cat, rs in by_cat.items():
        if len(rs) < cfg["min_samples"]:
            continue
        good = [r for r in rs if r["outcome"] in {"replied", "interview", "hired"}]
        hints = []
        if good:
            avg_words = sum(r.get("words", 0) for r in good) / len(good)
            hints.append(f"Proposals that got replies averaged {round(avg_words)} words.")
            if sum(1 for r in good if r.get("cited", 0) >= 2) >= len(good) / 2:
                hints.append("Replied proposals cited at least two specific past projects.")
            if sum(1 for r in good if not r.get("generic_opening")) == len(good):
                hints.append("None of the replied proposals used a generic opening.")
        out[cat] = {"n": len(rs), "reply_rate": round(len(good) / len(rs), 3),
                    "hire_rate": round(sum(r["outcome"] == "hired" for r in rs) / len(rs), 3),
                    "hints": hints, "promotion_rule": "outcome.min_samples"}
    return out
