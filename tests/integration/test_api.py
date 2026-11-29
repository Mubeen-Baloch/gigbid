"""API end to end: sign up, onboard with a persona, analyse a job, approve from the 'UI', see it submitted."""
import os
import time

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    os.environ["MCP_MODE"] = "inprocess"
    os.environ["SCOUT_MAX_JOBS"] = "4"
    from agent import settings
    settings.reload()
    os.environ["GIGSIM_INPROCESS"] = "1"
    os.environ["REVIEWER_EMAIL"], os.environ["REVIEWER_PASSWORD"] = "reviewer@gigbid.dev", "review-pass-123"
    from datetime import timedelta

    from apps.api.main import app
    from gigsim import app as gs
    gs.get_world().offset = timedelta(days=10)
    with TestClient(app) as c:
        yield c


def wait(c, h, path, pred, timeout=30):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = c.get(path, headers=h)
        if r.status_code == 200 and pred(r.json()):
            return r.json()
        time.sleep(0.3)
    raise AssertionError(f"timeout waiting on {path}: {r.status_code} {r.text[:300]}")


def test_reviewer_login_and_full_flow(client):
    c = client
    tok = c.post("/api/auth/login", json={"email": "reviewer@gigbid.dev", "password": "review-pass-123"}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    assert c.get("/api/auth/me", headers=h).json()["onboarded"]
    assert c.get("/api/health/marketplace", headers=h).json()["marketplace"]["ok"]
    c.post("/api/jobs/scout", headers=h)
    jobs = wait(c, h, "/api/jobs", lambda js: len(js) >= 3 and all(j["status"] not in ("queued", "analysing") for j in js[:3]))
    assert all(r["thread_id"].startswith("bid:reviewer:") for r in jobs)
    # analyse a known good dev job with force (so a draft exists regardless of the stream mix)
    jid = "dev-ai_ml_engineer-001"
    c.post(f"/api/jobs/{jid}/analyze", headers=h, params={"force": True})
    d = wait(c, h, f"/api/jobs/{jid}", lambda d: d["interrupt"] is not None, timeout=40)
    assert d["interrupt"]["preview"]["status"] == "dry_run"
    p = c.get(f"/api/proposals/{jid}", headers=h).json()
    assert p["paragraphs"] and p["evidence"]
    ev = c.get(f"/api/runs/{d['thread_id']}", headers=h).json()
    assert ev["history"] and ev["runs"]
    r = c.post(f"/api/proposals/{jid}/decision", headers=h, json={"action": "reject"})
    assert r.status_code == 422  # reason required
    r = c.post(f"/api/proposals/{jid}/decision", headers=h, json={"action": "approve",
                                                                 "approved_connects": p["preview"]["connects_cost"]})
    assert r.status_code == 200
    wait(c, h, f"/api/jobs/{jid}", lambda d: d["values"].get("status") == "submitted")
    again = c.post(f"/api/proposals/{jid}/decision", headers=h, json={"action": "approve"})
    assert again.status_code == 409  # cannot approve twice
    a = wait(c, h, "/api/analytics", lambda a: a["proposals_submitted"] >= 1)
    assert a["connects_spent"] > 0 and a["funnel"]["approved_and_sent"] >= 1


def test_tenant_isolation(client):
    c = client
    t = c.post("/api/auth/register", json={"email": "other@x.dev", "password": "password123"}).json()["token"]
    h = {"Authorization": f"Bearer {t}"}
    assert c.get("/api/jobs/dev-ai_ml_engineer-001", headers=h).status_code == 404
    assert c.get("/api/runs/bid:reviewer:dev-ai_ml_engineer-001", headers=h).status_code == 404
    assert c.get("/api/jobs", headers=h).json() == []
