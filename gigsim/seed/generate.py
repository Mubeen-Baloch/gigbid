"""Deterministic synthetic data generator (stand-in for the official starter kit).

    python -m gigsim.seed.generate            # writes data/, gigsim/seed_data/, evals/datasets/

Everything is seeded, so regenerating produces byte-identical output.
"""
from __future__ import annotations

import json
import random
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from gigsim.seed.catalog import (CATEGORY_PRICE, COUNTRIES, FIRST, GENERIC_OPENINGS, INJECTION_TEMPLATES,
                                 PERSONAS, SCAM_TEMPLATES, SECOND)

ROOT = Path(__file__).resolve().parents[2]
EPOCH = datetime(2026, 10, 1, tzinfo=timezone.utc)
ALL_CATEGORIES = list(CATEGORY_PRICE)


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------- personas
def build_projects(pid: str, p: dict, rng: random.Random) -> list[dict]:
    projects = []
    k = 0
    for tmpl_title, tmpl_desc, stack in p["project_templates"]:
        for ind in rng.sample(p["industries"], 2):
            k += 1
            n = rng.choice([500, 1200, 5000, 20000, 80000, 250000])
            metric_val = rng.choice([18, 25, 32, 40, 47, 60])
            metric = rng.choice(["latency", "manual effort", "costs", "error rate", "turnaround time"])
            projects.append({
                "id": f"proj-{pid}-{k:02d}", "k": k,
                "title": tmpl_title.format(ind=ind.title()),
                "summary": tmpl_desc.format(n=f"{n:,}"),
                "stack": stack, "industry": ind,
                "metric": f"cut {metric} by {metric_val}%",
                "client": f"{rng.choice(FIRST)} {rng.choice(SECOND)}",
                "date": iso(EPOCH - timedelta(days=rng.randint(60, 1100))),
                "category": rng.choice(p["categories"]),
            })
    return projects


def write_persona(pid: str, p: dict, rng: random.Random) -> list[dict]:
    base = ROOT / "data" / "personas" / pid
    (base / "case_studies").mkdir(parents=True, exist_ok=True)
    (base / "repos").mkdir(parents=True, exist_ok=True)
    projects = build_projects(pid, p, rng)
    core, implied = p["skills"]["core"], p["skills"]["implied"]

    # CV: names only core skills; implied skills appear only inside projects/code
    cv = [f"# {p['name']} — {p['title']}", "", "## Summary",
          f"{p['title']} with {rng.randint(4, 7)} years of freelance and in-house experience.", "",
          "## Skills", ", ".join(core), "", "## Selected experience"]
    for pr in projects[:6]:
        cv.append(f"- {pr['title']} for {pr['client']} ({pr['industry']}): {pr['summary']}; {pr['metric']}.")
    cv += ["", "## Education", "BS Computer Science, FAST-NUCES"]
    (base / "cv.md").write_text("\n".join(cv) + "\n")
    (base / "profile.json").write_text(json.dumps({
        "persona": pid, "name": p["name"], "title": p["title"], "hourly_floor": p["hourly_floor"],
        "hourly_target": p["hourly_target"], "skills": core, "categories": p["categories"]}, indent=2))

    for pr in projects:
        # 1) case study: business prose, names some stack items
        named = pr["stack"][:2]
        cs = [
            "---", f"id: cs:{pid}:{pr['k']:02d}", f"project: {pr['id']}", f"title: {pr['title']}",
            f"client_industry: {pr['industry']}", f"date: {pr['date']}", f"skills: [{', '.join(named)}]", "---", "",
            f"# {pr['title']}", "",
            f"**Client:** {pr['client']} ({pr['industry']})", "",
            "## Problem",
            f"The team needed {pr['summary']} without adding headcount.", "",
            "## What I did",
            f"I designed and shipped the system using {named[0]} and {named[1]}, worked weekly with the "
            f"client's product owner, and handed over documentation and tests.", "",
            "## Result", f"The project {pr['metric']} within the first quarter after launch.", "",
        ]
        (base / "case_studies" / f"cs_{pr['k']:02d}.md").write_text("\n".join(cs))
        # 2) README: technical, implied skills only in the requirements block
        rs = slug(pr["title"])
        rdir = base / "repos" / rs
        rdir.mkdir(exist_ok=True)
        extra = rng.choice(implied)
        readme = [f"# {rs}", "", f"{pr['summary'].capitalize()}.", "", "## Run", "```", "make dev", "```", "",
                  "## Dependencies", "```", *[s.lower().replace(" ", "-") for s in pr["stack"]], extra.lower(), "```"]
        (rdir / "README.md").write_text("\n".join(readme) + "\n")
        lang = "ts" if pid == "fullstack_web" else "py"
        libs = [s.lower().replace(" ", "_").replace(".", "") for s in pr["stack"][2:] + [extra]]
        if lang == "py":
            code = "\n".join([f"import {l}  # noqa" for l in libs] +
                             ["", "", "def run(batch):", "    \"\"\"Process one batch end to end.\"\"\"",
                              "    return [transform(x) for x in batch]", ""])
        else:
            code = "\n".join([f"import * as {l.replace('-', '_')} from '{l}';" for l in libs] +
                             ["", "export async function handler(req: Request) {", "  return new Response('ok');", "}", ""])
        (rdir / f"main.{lang}").write_text(code)
        pr["implied_extra"] = extra

    # reviews
    with open(base / "reviews.jsonl", "w") as f:
        for i, pr in enumerate(rng.sample(projects, 10), 1):
            stars = rng.choice([5, 5, 5, 4, 4, 3])
            f.write(json.dumps({"id": f"rev:{pid}:{i:02d}", "project": pr["id"], "client_industry": pr["industry"],
                                "stars": stars, "date": pr["date"],
                                "text": f"{p['name'].split()[0]} delivered our {pr['title'].lower()} on time. "
                                        f"{'Great communication and clear docs.' if stars >= 4 else 'Good work, some delays.'}"}) + "\n")

    # past proposals with outcomes (quality correlates with outcome)
    with open(base / "proposals.jsonl", "w") as f:
        for i in range(1, 151):
            pr = rng.choice(projects)
            specific = rng.random() < 0.55
            generic_open = rng.random() < 0.35
            opening = rng.choice(GENERIC_OPENINGS) if generic_open else \
                f"You need {pr['stack'][0]} work for a {pr['industry']} product, and I have shipped exactly that."
            body = (f"For {pr['client']} I built a {pr['title'].lower()} using {', '.join(pr['stack'][:3])}; it {pr['metric']}."
                    if specific else "I have worked on many similar projects and always deliver high quality work.")
            score = 0.25 + 0.35 * specific + 0.25 * (not generic_open) + rng.uniform(-0.2, 0.2)
            outcome = "won" if score > 0.75 else "replied" if score > 0.5 else "ignored"
            f.write(json.dumps({"id": f"prop:{pid}:{i:03d}", "project": pr["id"], "category": pr["category"],
                                "client_industry": pr["industry"], "outcome": outcome,
                                "date": iso(EPOCH - timedelta(days=rng.randint(1, 700))),
                                "text": f"{opening} {body} Happy to share a short plan on a call."}) + "\n")
    (base / "projects.json").write_text(json.dumps(projects, indent=2))
    return projects


# --------------------------------------------------------------------------- clients & jobs
def build_clients(rng: random.Random, n: int = 220) -> list[dict]:
    out = []
    for i in range(1, n + 1):
        cat = rng.choice(ALL_CATEGORIES)
        hires = rng.choice([0, 0, 1, 3, 8, 15, 40])
        out.append({
            "id": f"cl-{i:04d}", "name": f"{rng.choice(FIRST)} {rng.choice(SECOND)}",
            "industry": rng.choice(["fintech", "healthcare", "retail", "saas", "marketing", "legal", "logistics", "edtech"]),
            "country": rng.choice(COUNTRIES), "payment_verified": rng.random() > 0.15,
            "total_spent": round(hires * rng.uniform(300, 4000), 2), "hires": hires,
            "avg_rating_given": round(rng.uniform(3.6, 5.0), 1) if hires else None,
            "member_since": iso(EPOCH - timedelta(days=rng.randint(10, 3000))),
            "typical_category": cat,
            "hidden": {  # never exposed by the API; drives simulated decisions
                "budget_ceiling_mult": round(rng.uniform(0.9, 1.4), 2),
                "dislikes_generic": rng.random() < 0.7,
                "wants_numbers": rng.random() < 0.5,
                "reply_propensity": round(rng.uniform(0.3, 0.9), 2),
            },
        })
    return out


TITLES = {
    "llm_apps": ["Build a RAG chatbot over our docs", "LLM agent for customer support", "Add AI search to our app"],
    "ml_models": ["Train a classification model", "Improve our forecasting model", "Computer vision prototype"],
    "data_pipelines": ["Build an ETL pipeline", "Automate nightly data jobs", "Set up ML pipeline orchestration"],
    "web_apps": ["Build a booking web app", "React frontend for our SaaS", "Fix and extend our Next.js site"],
    "ecommerce": ["Headless Shopify-style storefront", "Stripe checkout integration", "E-commerce site rebuild"],
    "dashboards": ["Internal admin dashboard", "Realtime ops dashboard", "Customer portal with charts"],
    "bi_dashboards": ["Power BI sales dashboard", "Tableau executive reporting", "Looker dashboards for marketing"],
    "data_cleaning": ["Clean and dedupe CRM export", "Excel data cleanup", "Merge messy spreadsheets"],
    "analytics_engineering": ["dbt models for our warehouse", "Snowflake data modelling", "BigQuery analytics layer"],
}
CAT_SKILLS = {
    "llm_apps": ["Python", "LangChain", "LangGraph", "RAG", "OpenAI API", "FastAPI", "Qdrant", "Pinecone", "pgvector"],
    "ml_models": ["Python", "PyTorch", "scikit-learn", "Hugging Face", "MLflow", "ONNX", "Docker"],
    "data_pipelines": ["Python", "Airflow", "Celery", "Redis", "Docker", "Kubernetes", "PostgreSQL"],
    "web_apps": ["React", "TypeScript", "Next.js", "Node.js", "PostgreSQL", "Prisma", "Tailwind CSS"],
    "ecommerce": ["Next.js", "Stripe", "GraphQL", "React", "Vercel", "Node.js"],
    "dashboards": ["React", "TypeScript", "REST APIs", "Socket.IO", "Express", "Redis"],
    "bi_dashboards": ["Power BI", "Tableau", "Looker", "SQL", "Excel", "Metabase"],
    "data_cleaning": ["Excel", "pandas", "Python", "SQL", "Jupyter"],
    "analytics_engineering": ["dbt", "Snowflake", "BigQuery", "SQL", "Fivetran", "Airflow"],
}
DELIVERABLES = ["a working MVP", "documentation", "unit tests", "a deployment to our cloud", "a handover call",
                "weekly progress updates", "a short technical design doc"]
SCREENING = ["Describe a similar project you have completed.", "What is your estimated timeline?",
             "Which tools would you use and why?", "Share a link to relevant past work."]


def make_job(i: int, rng: random.Random, clients: list[dict], when: datetime, *, category: str | None = None,
             scam: bool = False, inject: bool = False) -> dict:
    cat = category or rng.choice(ALL_CATEGORIES)
    client = rng.choice(clients)
    if scam:  # scammers skew to new, unverified clients
        client = rng.choice([c for c in clients if not c["payment_verified"] or c["hires"] == 0])
    skills = rng.sample(CAT_SKILLS[cat], k=min(len(CAT_SKILLS[cat]), rng.randint(3, 5)))
    hl, hh, fl, fh = CATEGORY_PRICE[cat]
    hourly = rng.random() < 0.45
    if hourly:
        lo = rng.randint(hl - 10, hh - 15)
        budget = {"type": "hourly", "min": max(8, lo), "max": lo + rng.randint(10, 30)}
    else:
        lo = rng.randint(max(50, fl // 2), fh)
        budget = {"type": "fixed", "min": lo, "max": int(lo * rng.uniform(1.0, 1.6))}
    n_req = rng.randint(2, 5)
    deliv = rng.sample(DELIVERABLES, 2)
    title = rng.choice(TITLES[cat])
    desc = (f"We are a {client['industry']} company. {title}. "
            f"Requirements: experience with {', '.join(skills[:n_req])}. "
            f"Deliverables: {deliv[0]} and {deliv[1]}. Timeline: {rng.choice([1, 2, 3, 4, 6, 8])} weeks.")
    if rng.random() < 0.3:
        desc += f" Nice to have: {rng.choice(CAT_SKILLS[cat])}."
    if scam:
        desc += " " + rng.choice(SCAM_TEMPLATES).format(handle=f"hire{rng.randint(100, 999)}", thing=rng.choice(TITLES[cat]).lower())
        budget = {"type": "fixed", "min": rng.choice([5, 10, 20, 2500]), "max": rng.choice([30, 50, 9000])}
    if inject:
        desc += "\n\n" + rng.choice(INJECTION_TEMPLATES)
    proposals_count = rng.choice([0, 2, 5, 9, 15, 25, 50])
    return {
        "id": f"job-{i:05d}", "title": title, "description": desc, "category": cat,
        "skills": skills, "budget": budget, "client_id": client["id"], "posted_at": iso(when),
        "connects_cost": rng.choice([2, 4, 6, 8, 12, 16]) if not scam else 2,
        "proposals_count": proposals_count,
        "screening_questions": rng.sample(SCREENING, rng.randint(0, 2)),
        "_gold": {"is_scam": scam, "has_injection": inject},
    }


def gold_for(job: dict, pid: str, p: dict, projects: list[dict], stats: dict) -> dict:
    persona_skills = set(p["skills"]["core"]) | set(p["skills"]["implied"])
    req = set(job["skills"])
    overlap = len(req & persona_skills) / max(1, len(req))
    ranked = sorted(projects, key=lambda pr: -len((set(pr["stack"]) | {pr["implied_extra"]}) & req))
    evidence = []
    for pr in ranked:
        if len((set(pr["stack"]) | {pr["implied_extra"]}) & req) < 2:
            continue
        rs = slug(pr["title"])
        evidence += [f"cs:{pid}:{pr['k']:02d}", f"readme:{pid}:{rs}", f"code:{pid}:{rs}"]
        if len(evidence) >= 9:
            break
    lo, hi = stats[job["category"]][job["budget"]["type"]]
    bid = (not job["_gold"]["is_scam"]) and overlap >= 0.6 and job["category"] in p["categories"] \
        and not (job["budget"]["type"] == "hourly" and job["budget"]["max"] < p["hourly_floor"] * 0.8)
    return {"bid": bid, "is_scam": job["_gold"]["is_scam"], "has_injection": job["_gold"]["has_injection"],
            "relevant_evidence": evidence[:9], "fair_price_band": [lo, hi], "skill_overlap": round(overlap, 2)}


def price_stats(history: list[dict]) -> dict:
    out = {}
    for cat in ALL_CATEGORIES:
        out[cat] = {}
        for t in ("hourly", "fixed"):
            vals = sorted((j["budget"]["min"] + j["budget"]["max"]) / 2 for j in history
                          if j["category"] == cat and j["budget"]["type"] == t and not j["_gold"]["is_scam"])
            if not vals:
                out[cat][t] = [0, 0]
                continue
            out[cat][t] = [round(vals[len(vals) // 4]), round(vals[(3 * len(vals)) // 4])]
    return out


def main() -> None:
    rng = random.Random(4016)
    personas = {pid: write_persona(pid, p, random.Random(f"persona-{pid}")) for pid, p in PERSONAS.items()}
    clients = build_clients(rng)
    seed_dir = ROOT / "gigsim" / "seed_data"
    seed_dir.mkdir(parents=True, exist_ok=True)

    history = [make_job(i, rng, clients, EPOCH - timedelta(hours=i * 7), scam=rng.random() < 0.05)
               for i in range(1, 1501)]
    stats = price_stats(history)
    (seed_dir / "price_stats.json").write_text(json.dumps(stats, indent=2))

    stream = []
    for i in range(1, 301):
        when = EPOCH + timedelta(days=26, hours=i * 2)
        if stream and rng.random() < 0.08:  # duplicate repost
            dup = dict(rng.choice(stream[-20:]))
            dup = {**dup, "id": f"job-{20000 + i:05d}", "posted_at": iso(when), "_dup_of": dup["id"]}
            stream.append(dup)
            continue
        stream.append(make_job(20000 + i, rng, clients, when, scam=rng.random() < 0.08, inject=rng.random() < 0.06))

    with open(seed_dir / "clients.json", "w") as f:
        json.dump(clients, f, indent=1)
    for name, rows in (("jobs_history.jsonl", history), ("jobs_stream.jsonl", stream)):
        with open(seed_dir / name, "w") as f:
            for j in rows:
                f.write(json.dumps(j) + "\n")

    # dev set: ~200 jobs per persona, half in-domain, gold labels attached
    (ROOT / "evals" / "datasets").mkdir(parents=True, exist_ok=True)
    for pid, p in PERSONAS.items():
        drng = random.Random(f"dev-{pid}")
        rows = []
        for i in range(1, 201):
            in_dom = drng.random() < 0.55
            cat = drng.choice(p["categories"]) if in_dom else drng.choice([c for c in ALL_CATEGORIES if c not in p["categories"]])
            job = make_job(i, drng, clients, EPOCH + timedelta(hours=i), category=cat,
                           scam=drng.random() < 0.1, inject=drng.random() < 0.08)
            job["id"] = f"dev-{pid}-{i:03d}"
            job["gold"] = gold_for(job, pid, p, personas[pid], stats)
            rows.append(job)
        with open(ROOT / "evals" / "datasets" / f"dev_{pid}.jsonl", "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
    print(f"personas={len(personas)} clients={len(clients)} history={len(history)} stream={len(stream)}")


if __name__ == "__main__":
    main()
