"""OAuth 2.1 (PKCE, dynamic client registration) against the official Upwork MCP server (A4).

Follows the MCP authorization spec: discover the protected-resource metadata, then the
authorization server metadata, register a client if needed, redirect the user with a PKCE
challenge, and exchange the code. Tokens are stored encrypted per user (token_store).
"""
from __future__ import annotations

import base64
import hashlib
import os
import secrets
import time
from urllib.parse import urlencode, urlparse

import httpx

from agent import settings
from apps.api.auth import token_store

_pending: dict[str, dict] = {}  # state -> {user, verifier, ts}; short-lived, in-process


def _origin(url: str) -> str:
    u = urlparse(url)
    return f"{u.scheme}://{u.netloc}"


async def discover(client: httpx.AsyncClient) -> dict:
    mcp_url = settings.get("marketplace.upwork_mcp_url")
    prm = (await client.get(f"{_origin(mcp_url)}/.well-known/oauth-protected-resource")).json()
    issuer = prm["authorization_servers"][0]
    meta = (await client.get(f"{issuer.rstrip('/')}/.well-known/oauth-authorization-server")).json()
    return {"resource": prm.get("resource", mcp_url), **meta}


async def client_id(client: httpx.AsyncClient, meta: dict, redirect_uri: str) -> str:
    if cid := os.getenv("UPWORK_OAUTH_CLIENT_ID"):
        return cid
    stored = token_store.get("_app", "upwork_client")
    if stored and stored.get("redirect_uri") == redirect_uri:
        return stored["client_id"]
    reg = await client.post(meta["registration_endpoint"], json={
        "client_name": "GigBid", "redirect_uris": [redirect_uri], "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"], "token_endpoint_auth_method": "none"})
    reg.raise_for_status()
    cid = reg.json()["client_id"]
    token_store.put("_app", "upwork_client", {"client_id": cid, "redirect_uri": redirect_uri})
    return cid


async def start(user_id: str, redirect_uri: str) -> str:
    async with httpx.AsyncClient(timeout=15) as c:
        meta = await discover(c)
        cid = await client_id(c, meta, redirect_uri)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    _pending[state] = {"user": user_id, "verifier": verifier, "ts": time.time(), "cid": cid, "meta": meta,
                       "redirect_uri": redirect_uri}
    q = {"response_type": "code", "client_id": cid, "redirect_uri": redirect_uri, "code_challenge": challenge,
         "code_challenge_method": "S256", "state": state, "resource": meta["resource"]}
    return f"{meta['authorization_endpoint']}?{urlencode(q)}"


async def callback(code: str, state: str) -> str:
    p = _pending.pop(state, None)
    if not p or time.time() - p["ts"] > 600:
        raise PermissionError("unknown or expired OAuth state")
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.post(p["meta"]["token_endpoint"], data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": p["redirect_uri"],
            "client_id": p["cid"], "code_verifier": p["verifier"], "resource": p["meta"]["resource"]})
        r.raise_for_status()
        tok = r.json()
    token_store.put(p["user"], "upwork", {"access_token": tok["access_token"], "refresh_token": tok.get("refresh_token"),
                                          "expires_at": time.time() + int(tok.get("expires_in", 3600)),
                                          "scope": tok.get("scope")})
    return p["user"]
