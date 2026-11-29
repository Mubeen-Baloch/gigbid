"""Proposal Writer, claim verification, Critic and Compliance Guard."""
from __future__ import annotations

import re
from pathlib import Path

import yaml
from langgraph.runtime import Runtime

from agent import guardrails, llm, settings
from agent.context import Deps
from agent.handoffs import (
    Claim,
    ComplianceIssue,
    ComplianceVerdict,
    Critique,
    EvidenceRef,
    FitReport,
    JobSpec,
    PriceQuote,
    ProposalDraft,
)
from agent.memory import store as memory
from agent.nodes.base import node
from rag.index.embed import tokenize
from rag.models import Evidence
from rag.verify import CITE, split_sentences, verify

ROOT = Path(__file__).resolve().parents[2]
GENERIC_OPEN = re.compile(r"(?i)^(dear|hello|hi|greetings)\b|hiring manager|i am (a|an|the|very)\b|i have read|"
                          r"passionate|best fit|can start immediately")
METRIC = re.compile(r"(?i)\b(cut|reduced|increased|improved) ([a-z ]{3,30}?) by (\d+%)")


# ------------------------------------------------------------------ helpers
def pick_evidence(fit: FitReport, limit: int = 6) -> list[EvidenceRef]:
    seen, out = set(), []
    for strength in ("strong", "partial"):
        for m in fit.matrix:
            if m.strength != strength:
                continue
            for e in m.evidence:
                if e.id not in seen and e.type in {"case_study", "readme", "review", "code", "upload", "cv"}:
                    seen.add(e.id)
                    out.append(e)
    for m in fit.matrix:  # past proposals only if nothing else
        for e in m.evidence:
            if e.id not in seen and len(out) < 2:
                seen.add(e.id)
                out.append(e)
    return out[:limit]


def apply_style(text: str, rules: list[dict]) -> str:
    ids = {r["id"] for r in rules}
    if "cut_first_sentence" in ids:
        s = split_sentences(text)
        if len(s) > 3:
            text = text.replace(s[0], "", 1).strip()
    for r in rules:
        if r["id"].startswith("avoid:"):
            w = r["id"].split(":", 1)[1]
            text = re.sub(rf"(?i)\b{re.escape(w)}\b\s*", "", text)
    if "no_exclamations" in ids:
        text = text.replace("!", ".")
    return re.sub(r"[ \t]{2,}", " ", text).strip()


def baseline_letter(spec: JobSpec, fit: FitReport, ev: list[EvidenceRef], price: PriceQuote | None,
                    notes: list[str], strategy: str = "evidence_first") -> tuple[str, list[str]]:
    strong = [m.requirement for m in fit.matrix if m.strength == "strong"]
    gaps = [m.requirement for m in fit.matrix if m.strength == "none"]
    ind = f"{spec.client_industry} " if spec.client_industry else ""
    goal = re.sub(r"\bour\b", "your", spec.title.rstrip("."))
    goal = goal[0].lower() + goal[1:] if goal else "deliver this project"
    reqs = (strong or spec.requirements)[:3]
    need = ", ".join(reqs[:-1]) + (" and " if len(reqs) > 1 else "") + reqs[-1] if reqs else "the right skills"
    lines = [f"You need {need} to {goal} for your {ind}team, delivered as "
             f"{' and '.join(spec.deliverables[:2]) or 'a working first version'}."]
    used, projects = 0, set()
    for i, e in enumerate(ev, 1):
        if used >= 2 or e.type not in {"case_study", "readme", "upload"} or (e.project and e.project in projects):
            continue
        what = _summary(e)
        if not what:
            continue
        etoks = set(tokenize(f"{e.title} {e.snippet}"))
        stack = [sk for sk in spec.skills if set(tokenize(sk)) and set(tokenize(sk)) <= etoks][:3]
        ind = _industry(e)
        lines.append(f"For a{'n' if (ind or 'x')[0] in 'aeiou' else ''} {ind + ' ' if ind else ''}client I built "
                     f"{_article(what)}{' using ' + ', '.join(stack) if stack else ''} [E{i}].")
        m = METRIC.search(e.snippet)
        if m:
            lines.append(f"That project {m.group(1).lower()} {m.group(2).strip()} by {m.group(3)} [E{i}].")
        projects.add(e.project)
        used += 1
    rev = next((i for i, e in enumerate(ev, 1) if e.type == "review"), None)
    if rev:
        lines.append(f"A past client review mentions on-time delivery [E{rev}].")
    if gaps:
        lines.append(f"For {', '.join(gaps[:2])}, I would start with a short spike and agree the approach with you "
                     f"before building on it.")
    if spec.hidden_needs:
        lines.append(f"I would also plan for {spec.hidden_needs[0]} from the start.")
    plan = spec.deliverables or ["a working first version", "handover documentation"]
    n = int(spec.timeline_weeks or 0)
    tl = f" within {n} week{'s' if n != 1 else ''}" if n else ""
    lines.append(f"My plan is to deliver {', then '.join(plan[:3])}{tl}, with a check-in at each milestone.")
    if price:
        unit = "/hour" if price.budget_type == "hourly" else " for the fixed scope"
        lines.append(f"My proposed rate is ${price.amount:g}{unit}.")
    lines.append("Would a 15 minute call this week work to confirm scope?")
    if strategy == "short":  # X2 variant B: opening, best evidence, rate, call to action
        keep = [lines[0]] + [ln for ln in lines if "[E" in ln][:1] + lines[-2:]
        lines = list(dict.fromkeys(keep))
    elif strategy == "plan_first":  # X2 variant C: plan before evidence
        plan_i = next((i for i, ln in enumerate(lines) if ln.startswith("My plan")), None)
        if plan_i:
            lines.insert(1, lines.pop(plan_i))
    if any("long" in n for n in notes):
        lines = lines[:2] + lines[-3:]
    answers = []
    for q in spec.screening_questions:
        if "timeline" in q.lower():
            answers.append(f"I estimate {int(spec.timeline_weeks or 2)} weeks, with milestones every week.")
        elif ev:
            t = (ev[0].title or ev[0].id).replace("-", " ")
            answers.append(f"The closest past work is the {t} [E1]; I can walk you through it on a call.")
        else:
            answers.append("I have not done this exact project; I would start with a short paid discovery step.")
    return " ".join(lines), answers


def _summary(e: EvidenceRef) -> str:
    """A short, quotable description of what the evidence item shows."""
    for line in e.snippet.splitlines():
        line = line.strip(" #*")
        if not line or line.lower().startswith(("client:", "id:", "---")) or line == e.title:
            continue
        if e.type == "case_study" and line.lower().startswith("the team needed"):
            return line[len("the team needed"):].split(" without")[0].strip(" .")
        if e.type in {"readme", "upload"} and len(line.split()) >= 3:
            return line.rstrip(".")[:160]
    return (e.title or "").replace("-", " ").strip()


def _industry(e: EvidenceRef) -> str:
    head = (e.title or "").replace("-", " ").split(" ")[0].lower()
    return head if head and head in e.snippet.lower() + " " + (e.title or "").lower() and len(head) > 3 else ""


def _article(phrase: str) -> str:
    p = phrase[0].lower() + phrase[1:]
    return p if re.match(r"(?i)^(a|an|the)\b", p) else ("an " if p[0] in "aeiou" else "a ") + p


def evidence_block(ev: list[EvidenceRef]) -> str:
    return "\n".join(f"[E{i}] ({e.type}: {e.title or e.id}) {e.snippet[:500]}" for i, e in enumerate(ev, 1))


# ------------------------------------------------------------------ Writer
@node("writer")
async def writer(state, runtime: Runtime[Deps]):
    a = state["analyses"]
    spec, fit = JobSpec(**a["job_spec"]), FitReport(**a["fit"])
    price = PriceQuote(**state["price"]) if state.get("price") else None
    ev = pick_evidence(fit)
    crit = state.get("critiques") or []
    notes = crit[-1]["issues"] if crit and crit[-1]["verdict"] == "revise" else []
    store = runtime.store
    rules = await memory.style_rules(store, runtime.context.user_id)
    hints = await memory.outcome_hints(store, runtime.context.user_id, spec.category)
    max_chars = int((state.get("policy") or {}).get("max_proposal_chars", 5000))

    strategy = runtime.context.profile.get("proposal_strategy") or settings.get("writer.strategy", "evidence_first")

    def base():
        letter, answers = baseline_letter(spec, fit, ev, price, notes, strategy)
        return ProposalDraft(cover_letter=letter, screening_answers=answers, evidence=ev)

    out, usage = await llm.call("writer", "writer", {
        "job_spec": spec.model_dump(exclude={"job_id"}), "price": price.model_dump() if price else None,
        "evidence": evidence_block(ev), "job_text": guardrails.strip_injection(state["job"].get("description", "")),
        "style_rules": "\n".join(f"- {r['rule']}" for r in rules) or "(none yet)",
        "outcome_hints": "\n".join((hints or {}).get("hints", [])) or "(not enough outcomes yet)",
        "max_chars": max_chars, "strategy": settings.get(f"writer.strategies.{strategy}", ""),
        "revision_notes": ("Revise the previous draft. Critic issues:\n- " + "\n- ".join(notes)) if notes else ""},
        schema=ProposalDraft, baseline=base)
    out.evidence = ev  # the writer may not invent evidence entries
    out.cover_letter = apply_style(out.cover_letter, rules)[:max_chars]
    version = len(state.get("drafts") or []) + 1
    out.version, out.author = version, "writer"
    revision = (state.get("revision") or 0) + (1 if notes else 0)
    return {"draft": out.model_dump(), "revision": revision, "status": "verifying", "usage": [usage]}


# ------------------------------------------------------------------ claim verification (B3)
async def verify_draft(draft: ProposalDraft, use_llm: bool = True) -> tuple[ProposalDraft, dict, list[dict]]:
    ev = [Evidence(item_id=e.id, type=e.type, source=e.source, title=e.title, snippet=f"{e.title}\n{e.snippet}", score=e.score,
                   project=e.project, outcome=e.outcome) for e in draft.evidence]
    usages: list[dict] = []
    rep = verify(draft.cover_letter, ev)
    if use_llm and settings.config()["profile"] != "fake":
        for c in rep.claims:
            if c.status != "partial":
                continue
            word, u = await llm.call("verifier", "verifier", {"sentence": c.sentence, "evidence": "\n".join(
                f"[{e.item_id}] {e.snippet}" for e in ev if e.item_id in c.evidence_ids)}, baseline=lambda: "partial")
            usages.append(u)
            w = str(word).strip().lower()
            c.status = "unsupported" if w.startswith("unsupported") else "supported" if w.startswith("supported") else "partial"
        bad = {c.sentence for c in rep.claims if c.status == "unsupported"}
        rep.unsupported_before = len(bad)
        rep.text_after = " ".join(s for s in split_sentences(draft.cover_letter) if s not in bad)
    answers = []
    removed_answers = 0
    for a in draft.screening_answers:
        r = verify(a, ev)
        answers.append(r.text_after or "I would be glad to discuss this on a call.")
        removed_answers += r.unsupported_before
    after = verify(rep.text_after, ev)
    cited = set(CITE.findall(rep.text_after))
    new = draft.model_copy(update={
        "cover_letter": rep.text_after, "screening_answers": answers,
        "claims": [Claim(sentence=c.sentence, evidence_ids=c.evidence_ids, status=c.status) for c in after.claims],
        "unsupported_before_verification": rep.unsupported_before + removed_answers,
        "unsupported_after_verification": after.unsupported_before})
    report = {"n_claims": rep.n_claims, "unsupported_before": rep.unsupported_before + removed_answers,
              "unsupported_after": after.unsupported_before, "partial": after.partial,
              "removed": [c.sentence for c in rep.claims if c.status == "unsupported"],
              "cited": sorted(cited), "claims": [c.model_dump() for c in rep.claims]}
    return new, report, usages


@node("verifier")
async def verifier(state, runtime: Runtime[Deps]):
    draft, report, usages = await verify_draft(ProposalDraft(**state["draft"]))
    return {"draft": draft.model_dump(), "verification": report, "status": "critiquing", "usage": usages}


# ------------------------------------------------------------------ Critic
def critic_checks(draft: ProposalDraft, spec: JobSpec, verification: dict, max_chars: int) -> list[str]:
    text = draft.cover_letter
    issues = []
    words = len(text.split())
    if words < 60:
        issues.append(f"too short ({words} words); add one specific detail about the client's problem")
    if words > 240:
        issues.append(f"too long ({words} words); cut to under 220")
    if len(text) > max_chars:
        issues.append(f"over the platform limit ({len(text)}/{max_chars} characters)")
    first = (split_sentences(text) or [""])[0]
    if GENERIC_OPEN.search(first):
        issues.append("generic opening; start with the client's problem")
    lt = text.lower()
    specifics = [s for s in [*spec.skills, *spec.deliverables, spec.client_industry or ""] if s and s.lower() in lt]
    if len(specifics) < 2:
        issues.append("not personalised: mention at least two specifics from the job post")
    if verification.get("partial", 0) > 1:
        issues.append(f"{verification['partial']} claims are only partly supported; make them match the evidence")
    if spec.screening_questions and len(draft.screening_answers) < len(spec.screening_questions):
        issues.append("not every screening question is answered")
    if not verification.get("cited"):
        issues.append("no evidence cited; reference at least one past project")
    return issues


@node("critic")
async def critic(state, runtime: Runtime[Deps]):
    spec = JobSpec(**state["analyses"]["job_spec"])
    draft = ProposalDraft(**state["draft"])
    max_chars = int((state.get("policy") or {}).get("max_proposal_chars", 5000))
    issues = critic_checks(draft, spec, state.get("verification", {}), max_chars)
    base = Critique(verdict="revise" if issues else "pass", score=round(max(0.0, 1 - 0.2 * len(issues)), 2),
                    issues=issues)
    out, usage = await llm.call("critic", "critic", {"job_spec": spec.model_dump(), "verification": state.get("verification"),
                                                     "checks": issues, "draft": draft.cover_letter},
                                schema=Critique, baseline=lambda: base)
    out.issues = list(dict.fromkeys([*issues, *out.issues]))
    if issues:
        out.verdict = "revise"
    loops = state.get("revision") or 0
    limit = settings.get("budgets.critic_max_loops")
    status = "revising" if out.verdict == "revise" and loops < limit else "compliance"
    return {"critiques": [{**out.model_dump(), "loop": loops}], "status": status, "usage": [usage]}


def after_critic(state) -> str:
    if state.get("status") in {"needs_attention", "dead_letter", "degraded_queued"}:
        return "end"
    return "writer" if state.get("status") == "revising" else "compliance"


# ------------------------------------------------------------------ Compliance Guard
def policy_rules() -> dict:
    return yaml.safe_load((ROOT / settings.get("policy.pack")).read_text())


def enforce(text: str, max_chars: int | None = None) -> ComplianceVerdict:
    """Deterministic enforcement of the policy pack. Runs on every outgoing text, including user edits."""
    p = policy_rules()
    issues: list[ComplianceIssue] = []
    out = text
    for r in p.get("redact", []):
        for m in re.finditer(r["pattern"], out):
            issues.append(ComplianceIssue(rule=r["id"], action="removed", excerpt=m.group(0)[:80], reason=r["reason"]))
        out = re.sub(r["pattern"], "", out)
    for r in p.get("rewrite", []):
        for m in re.finditer(r["pattern"], out):
            issues.append(ComplianceIssue(rule=r["id"], action="rewritten", excerpt=m.group(0)[:80], reason=r["reason"]))
        out = re.sub(r["pattern"], r["replacement"], out)
    block = None
    for r in p.get("block", []):
        m = re.search(r["pattern"], out)
        if m:
            issues.append(ComplianceIssue(rule=r["id"], action="blocked", excerpt=m.group(0)[:80], reason=r["reason"]))
            block = r["reason"]
    limit = max_chars or p.get("limits", {}).get("max_proposal_chars", 5000)
    if len(out) > limit:
        issues.append(ComplianceIssue(rule="max_chars", action="blocked", excerpt=f"{len(out)} chars",
                                      reason=f"Over the platform limit of {limit} characters"))
        block = block or f"Over the platform limit of {limit} characters"
    if guardrails.detect_injection(out):
        issues.append(ComplianceIssue(rule="injection_echo", action="blocked", excerpt=guardrails.detect_injection(out)[0][:80],
                                      reason="Outgoing text repeats injected instructions"))
        block = block or "Outgoing text repeats injected instructions"
    out = re.sub(r"\s{2,}", " ", out).replace(" .", ".").replace(" ,", ",").strip()
    return ComplianceVerdict(allowed=block is None, issues=issues, cleaned_text=out, block_reason=block)


async def compliance_check(text: str, max_chars: int) -> tuple[ComplianceVerdict, list[dict]]:
    v = enforce(text, max_chars)
    usages = []
    if settings.config()["profile"] != "fake":
        rules = policy_rules()
        res, u = await llm.call("compliance", "compliance", {
            "policy": (ROOT / "data/policy_pack/policy.md").read_text(), "llm_checks": rules.get("llm_checks", []),
            "text": v.cleaned_text}, schema=ComplianceVerdict, baseline=lambda: v)
        usages.append(u)
        for i in res.issues:
            if i.action == "blocked" and not v.block_reason:
                v.allowed, v.block_reason = False, i.reason
            if i.rule not in {x.rule for x in v.issues}:
                v.issues.append(i.model_copy(update={"action": "flagged" if i.action != "blocked" else "blocked"}))
    return v, usages


@node("compliance")
async def compliance(state, runtime: Runtime[Deps]):
    draft = ProposalDraft(**state["draft"])
    max_chars = int((state.get("policy") or {}).get("max_proposal_chars", 5000))
    v, usages = await compliance_check(draft.cover_letter, max_chars)
    answers = [enforce(a).cleaned_text for a in draft.screening_answers]
    draft = draft.model_copy(update={"cover_letter": v.cleaned_text, "screening_answers": answers})
    return {"compliance": v.model_dump(), "draft": draft.model_dump(), "drafts": [draft.model_dump()],
            "status": "preview", "usage": usages}
