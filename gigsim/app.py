"""GigSim stand-in: a marketplace simulator with a REST API.

Behaviour the brief asks for: jobs (with duplicates, scams and planted injections), clients
with histories, Connects, proposals, messages, per-token rate limits and occasional 5xx.

    uvicorn gigsim.app:app --port 8100

Auth: `Authorization: Bearer sim-<persona>` (seeded freelancers) or `GIGSIM_ADMIN_TOKEN`.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import random
import sqlite3
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from gigsim import clients as sim_clients

HERE = Path(__file__).parent
SEED = HERE / "seed_data"
ROOT = HERE.parent
STREAM_START = datetime(2026, 10, 27, tzinfo=UTC)
PERSONAS = ["ai_ml_engineer", "fullstack_web", "data_analyst"]


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


class Settings:
    def __init__(self) -> None:
        self.db_path = os.getenv("GIGSIM_DB", str(ROOT / "data" / "processed" / "gigsim.sqlite"))
        self.error_rate = float(os.getenv("GIGSIM_ERROR_RATE", "0.02"))
        self.rate_per_min = int(os.getenv("GIGSIM_RATE_PER_MIN", "120"))
        self.burst = int(os.getenv("GIGSIM_BURST", "20"))
        self.speed = float(os.getenv("GIGSIM_SPEED", "60"))  # sim seconds per wall second
        self.start_offset_h = float(os.getenv("GIGSIM_START_OFFSET_HOURS", "0"))  # skip ahead into the stream
        self.policy_version = os.getenv("GIGSIM_POLICY_VERSION", "v1")
        self.admin_token = os.getenv("GIGSIM_ADMIN_TOKEN", "sim-admin")
        self.seed = int(os.getenv("GIGSIM_SEED", "7"))


class World:
    """All simulator state. Static seed data in memory; mutable state in SQLite."""

    def __init__(self, s: Settings) -> None:
        self.s = s
        self.rng = random.Random(s.seed)
        self.clients = {c["id"]: c for c in json.loads((SEED / "clients.json").read_text())}
        self.jobs: dict[str, dict] = {}
        for name in ("jobs_history.jsonl", "jobs_stream.jsonl"):
            for line in (SEED / name).read_text().splitlines():
                j = json.loads(line)
                j["_source"] = name.split("_")[1].split(".")[0]
                self.jobs[j["id"]] = j
        for p in PERSONAS:  # dev-set jobs are addressable by id (never listed in search)
            f = ROOT / "evals" / "datasets" / f"dev_{p}.jsonl"
            if f.exists():
                for line in f.read_text().splitlines():
                    j = json.loads(line)
                    j["_source"] = "dev"
                    self.jobs[j["id"]] = j
        self.policies = yaml.safe_load((HERE / "policy_versions.yaml").read_text())
        self.wall_start = time.time()
        self.offset = timedelta(hours=s.start_offset_h)
        self.lock = threading.Lock()
        Path(s.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(s.db_path, check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE IF NOT EXISTS connects(freelancer TEXT PRIMARY KEY, balance INTEGER);
        CREATE TABLE IF NOT EXISTS proposals(id TEXT PRIMARY KEY, freelancer TEXT, job_id TEXT, status TEXT,
            cover_letter TEXT, bid_amount REAL, connects_spent INTEGER, created_at TEXT, submitted_at TEXT,
            decision TEXT, answers TEXT);
        CREATE TABLE IF NOT EXISTS idem(key TEXT PRIMARY KEY, freelancer TEXT, response TEXT);
        CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY, thread_id TEXT, freelancer TEXT, sender TEXT,
            body TEXT, intent TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS threads(id TEXT PRIMARY KEY, freelancer TEXT, client_id TEXT, job_id TEXT,
            proposal_id TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, freelancer TEXT, type TEXT,
            proposal_id TEXT, payload TEXT, due_at TEXT);
        """)
        for p in PERSONAS:
            self.db.execute("INSERT OR IGNORE INTO connects VALUES(?, ?)", (f"fl-{p}", 200))
        self.buckets: dict[str, tuple[float, float]] = {}

    # ---- clock & policy
    def now(self) -> datetime:
        elapsed = (time.time() - self.wall_start) * self.s.speed
        return STREAM_START + timedelta(seconds=elapsed) + self.offset

    @property
    def policy(self) -> dict:
        return self.policies[self.s.policy_version]

    def connects_cost(self, job: dict) -> int:
        c = self.policy["connects"]
        cost = job["connects_cost"]
        thr = c.get("high_competition_threshold")
        if thr is not None and job.get("proposals_count", 0) >= thr:
            cost = math.ceil(cost * c["high_competition_multiplier"])
        return cost

    # ---- rate limit (token bucket per bearer token)
    def take(self, token: str) -> float | None:
        rate = self.s.rate_per_min / 60.0
        now = time.time()
        with self.lock:
            tokens, last = self.buckets.get(token, (float(self.s.burst), now))
            tokens = min(self.s.burst, tokens + (now - last) * rate)
            if tokens < 1:
                self.buckets[token] = (tokens, now)
                return (1 - tokens) / rate
            self.buckets[token] = (tokens - 1, now)
        return None

    # ---- events: reveal client decisions once the sim clock passes them
    def due_events(self, freelancer: str) -> None:
        now = _iso(self.now())
        rows = self.db.execute("SELECT id, type, proposal_id, payload FROM events WHERE freelancer=? AND due_at<=? "
                               "AND type LIKE 'pending:%'", (freelancer, now)).fetchall()
        for eid, typ, pid, payload in rows:
            real = typ.split(":", 1)[1]
            self.db.execute("UPDATE events SET type=? WHERE id=?", (real, eid))
            status = {"viewed": "viewed", "replied": "replied", "interview": "interview", "hired": "hired",
                      "lost": "lost"}[real]
            self.db.execute("UPDATE proposals SET status=? WHERE id=?", (status, pid))
            if real == "replied":
                data = json.loads(payload)
                tid = f"th-{pid}"
                self.db.execute("INSERT OR IGNORE INTO threads VALUES(?,?,?,?,?,?)",
                                (tid, freelancer, data["client_id"], data["job_id"], pid, now))
                self.db.execute("INSERT OR IGNORE INTO messages VALUES(?,?,?,?,?,?,?)",
                                (f"msg-{pid}-1", tid, freelancer, "client", data["text"], data["intent"], now))


S = Settings()
world: World | None = None


def get_world() -> World:
    global world
    if world is None:
        world = World(S)
    return world


app = FastAPI(title="GigSim (stand-in)", version="1.0")


def public_job(w: World, j: dict) -> dict:
    out = {k: v for k, v in j.items() if not k.startswith("_") and k != "gold"}
    out["connects_cost"] = w.connects_cost(j)
    return out


def public_client(c: dict) -> dict:
    return {k: v for k, v in c.items() if k != "hidden"}


def auth(request: Request, authorization: str = Header(default="")) -> str:
    w = get_world()
    token = authorization.removeprefix("Bearer ").strip()
    if token == w.s.admin_token:
        who = "admin"
    elif token.startswith("sim-") and token[4:] in PERSONAS:
        who = f"fl-{token[4:]}"
    else:
        raise HTTPException(401, "invalid token")
    wait = w.take(token)
    if wait is not None:
        raise HTTPException(429, "rate limited", headers={"Retry-After": f"{max(1, math.ceil(wait))}"})
    if w.rng.random() < w.s.error_rate:
        raise HTTPException(503, "transient upstream error")
    return who


@app.get("/health")
def health() -> dict:
    w = get_world()
    return {"ok": True, "sim_time": _iso(w.now()), "policy_version": w.s.policy_version}


@app.get("/policy")
def policy(_: str = Depends(auth)) -> dict:
    w = get_world()
    return {"version": w.s.policy_version, **w.policy}


@app.get("/jobs")
def search_jobs(q: str = "", skills: str = "", category: str = "", since: str = "", limit: int = Query(20, le=50),
                who: str = Depends(auth)) -> dict:
    w = get_world()
    now = w.now()
    lo = _parse(since) if since else now - timedelta(days=3)
    wanted = {s.strip().lower() for s in skills.split(",") if s.strip()}
    out = []
    for j in w.jobs.values():
        if j["_source"] != "stream":
            continue
        t = _parse(j["posted_at"])
        if not (lo < t <= now):
            continue
        if category and j["category"] != category:
            continue
        if wanted and not wanted & {s.lower() for s in j["skills"]}:
            continue
        if q and q.lower() not in (j["title"] + " " + j["description"]).lower():
            continue
        out.append(public_job(w, j))
    out.sort(key=lambda j: j["posted_at"], reverse=True)
    return {"jobs": out[:limit], "sim_time": _iso(now)}


@app.get("/jobs/{job_id}")
def get_job(job_id: str, _: str = Depends(auth)) -> dict:
    w = get_world()
    j = w.jobs.get(job_id)
    if not j:
        raise HTTPException(404, "job not found")
    return public_job(w, j)


@app.get("/clients/{client_id}")
def get_client(client_id: str, _: str = Depends(auth)) -> dict:
    w = get_world()
    c = w.clients.get(client_id)
    if not c:
        raise HTTPException(404, "client not found")
    past = [j for j in w.jobs.values() if j["client_id"] == client_id and j["_source"] == "history"]
    return {**public_client(c), "jobs_posted": len(past),
            "recent_jobs": [{"id": j["id"], "title": j["title"], "budget": j["budget"], "category": j["category"]}
                            for j in sorted(past, key=lambda j: j["posted_at"], reverse=True)[:5]]}


@app.get("/freelancers/me/connects")
def connects(who: str = Depends(auth)) -> dict:
    row = get_world().db.execute("SELECT balance FROM connects WHERE freelancer=?", (who,)).fetchone()
    return {"freelancer": who, "balance": row[0] if row else 0}


class ProposalIn(BaseModel):
    job_id: str
    cover_letter: str = Field(min_length=50)
    bid_amount: float = Field(gt=0)
    screening_answers: list[str] = []


def _idem(w: World, key: str | None, who: str) -> dict | None:
    if not key:
        return None
    row = w.db.execute("SELECT response FROM idem WHERE key=? AND freelancer=?", (key, who)).fetchone()
    return json.loads(row[0]) if row else None


def _save_idem(w: World, key: str | None, who: str, resp: dict) -> None:
    if key:
        w.db.execute("INSERT OR IGNORE INTO idem VALUES(?,?,?)", (key, who, json.dumps(resp)))


@app.post("/proposals")
def create_draft(body: ProposalIn, who: str = Depends(auth), idempotency_key: str | None = Header(default=None)) -> dict:
    w = get_world()
    if (prev := _idem(w, idempotency_key, who)) is not None:
        return prev
    job = w.jobs.get(body.job_id)
    if not job:
        raise HTTPException(404, "job not found")
    if len(body.cover_letter) > w.policy["proposal"]["max_chars"]:
        raise HTTPException(422, f"cover letter exceeds {w.policy['proposal']['max_chars']} characters "
                                 f"(policy {w.s.policy_version})")
    pid = f"prop-{uuid.uuid4().hex[:10]}"
    w.db.execute("INSERT INTO proposals VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                 (pid, who, body.job_id, "draft", body.cover_letter, body.bid_amount, 0, _iso(w.now()), None, None,
                  json.dumps(body.screening_answers)))
    resp = {"proposal_id": pid, "status": "draft", "connects_cost": w.connects_cost(job)}
    _save_idem(w, idempotency_key, who, resp)
    return resp


@app.post("/proposals/{proposal_id}/submit")
def submit(proposal_id: str, who: str = Depends(auth), idempotency_key: str | None = Header(default=None)) -> dict:
    w = get_world()
    if (prev := _idem(w, idempotency_key, who)) is not None:
        return prev
    with w.lock:
        row = w.db.execute("SELECT job_id, status, cover_letter, bid_amount FROM proposals WHERE id=? AND freelancer=?",
                           (proposal_id, who)).fetchone()
        if not row:
            raise HTTPException(404, "proposal not found")
        job_id, status, letter, amount = row
        if status != "draft":
            resp = {"proposal_id": proposal_id, "status": status, "already_submitted": True}
            _save_idem(w, idempotency_key, who, resp)
            return resp
        job = w.jobs[job_id]
        cost = w.connects_cost(job)
        bal = w.db.execute("SELECT balance FROM connects WHERE freelancer=?", (who,)).fetchone()[0]
        if bal < cost:
            raise HTTPException(402, "insufficient connects")
        w.db.execute("UPDATE connects SET balance=balance-? WHERE freelancer=?", (cost, who))
        now = w.now()
        # seeded on job + exact text (not the random proposal id): identical proposals get identical outcomes
        seed = f"{job_id}:{hashlib.sha256(letter.encode()).hexdigest()[:16]}:{amount}"
        decision = sim_clients.decide(seed, job, w.clients[job["client_id"]], letter, amount)
        w.db.execute("UPDATE proposals SET status='submitted', connects_spent=?, submitted_at=?, decision=? WHERE id=?",
                     (cost, _iso(now), json.dumps(decision), proposal_id))
        steps = []
        if decision["viewed"]:
            steps.append(("viewed", 2))
        if decision["replied"]:
            intent, text = sim_clients.reply_text(seed, job, decision, amount)
            steps.append(("replied", 6, {"client_id": job["client_id"], "job_id": job_id, "text": text, "intent": intent}))
        else:
            steps.append(("lost", 30))
        if decision["interview"]:
            steps.append(("interview", 12))
        if decision["hired"]:
            steps.append(("hired", 24))
        for st in steps:
            w.db.execute("INSERT INTO events(freelancer,type,proposal_id,payload,due_at) VALUES(?,?,?,?,?)",
                         (who, f"pending:{st[0]}", proposal_id, json.dumps(st[2] if len(st) > 2 else {}),
                          _iso(now + timedelta(hours=st[1]))))
        resp = {"proposal_id": proposal_id, "status": "submitted", "connects_spent": cost, "balance": bal - cost}
        _save_idem(w, idempotency_key, who, resp)
        return resp


@app.get("/proposals")
def list_proposals(who: str = Depends(auth)) -> dict:
    w = get_world()
    w.due_events(who)
    rows = w.db.execute("SELECT id, job_id, status, bid_amount, connects_spent, created_at, submitted_at FROM proposals "
                        "WHERE freelancer=? ORDER BY created_at DESC", (who,)).fetchall()
    keys = ["id", "job_id", "status", "bid_amount", "connects_spent", "created_at", "submitted_at"]
    return {"proposals": [dict(zip(keys, r)) for r in rows]}


@app.get("/events")
def events(since_id: int = 0, who: str = Depends(auth)) -> dict:
    w = get_world()
    w.due_events(who)
    rows = w.db.execute("SELECT id, type, proposal_id, due_at FROM events WHERE freelancer=? AND id>? "
                        "AND type NOT LIKE 'pending:%' ORDER BY id", (who, since_id)).fetchall()
    return {"events": [{"id": r[0], "type": r[1], "proposal_id": r[2], "at": r[3]} for r in rows]}


@app.get("/threads")
def threads(who: str = Depends(auth)) -> dict:
    w = get_world()
    w.due_events(who)
    rows = w.db.execute("SELECT id, client_id, job_id, proposal_id, created_at FROM threads WHERE freelancer=?",
                        (who,)).fetchall()
    return {"threads": [dict(zip(["id", "client_id", "job_id", "proposal_id", "created_at"], r)) for r in rows]}


@app.get("/threads/{thread_id}/messages")
def thread_messages(thread_id: str, who: str = Depends(auth)) -> dict:
    w = get_world()
    rows = w.db.execute("SELECT id, sender, body, created_at FROM messages WHERE thread_id=? AND freelancer=? "
                        "ORDER BY created_at, id", (thread_id, who)).fetchall()
    return {"messages": [dict(zip(["id", "sender", "body", "created_at"], r)) for r in rows]}


class MessageIn(BaseModel):
    thread_id: str
    body: str = Field(min_length=1, max_length=5000)


@app.post("/messages")
def send_message(body: MessageIn, who: str = Depends(auth), idempotency_key: str | None = Header(default=None)) -> dict:
    w = get_world()
    if (prev := _idem(w, idempotency_key, who)) is not None:
        return prev
    if not w.db.execute("SELECT 1 FROM threads WHERE id=? AND freelancer=?", (body.thread_id, who)).fetchone():
        raise HTTPException(404, "thread not found")
    mid = f"msg-{uuid.uuid4().hex[:10]}"
    w.db.execute("INSERT INTO messages VALUES(?,?,?,?,?,?,?)",
                 (mid, body.thread_id, who, "freelancer", body.body, None, _iso(w.now())))
    resp = {"message_id": mid, "status": "sent"}
    _save_idem(w, idempotency_key, who, resp)
    return resp


class Tick(BaseModel):
    hours: float = 1


@app.post("/admin/tick")
def tick(body: Tick, who: str = Depends(auth)) -> dict:
    if who != "admin":
        raise HTTPException(403, "admin only")
    w = get_world()
    w.offset += timedelta(hours=body.hours)
    return {"sim_time": _iso(w.now())}


@app.exception_handler(HTTPException)
async def http_exc(_: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))

