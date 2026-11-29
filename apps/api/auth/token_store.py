"""Encrypted per-user marketplace credentials (OAuth tokens for Upwork, API keys for GigSim).

Tokens are encrypted with Fernet (AES-128-CBC + HMAC) using TOKEN_ENC_KEY, scoped by user,
and never logged. Shared by the API (writes) and the Marketplace MCP server (reads).
"""
from __future__ import annotations

import json
import os
import time
from functools import lru_cache

from cryptography.fernet import Fernet
from sqlalchemy import Column, Float, MetaData, String, Table, Text, create_engine, select

meta = MetaData()
tokens = Table(
    "oauth_tokens", meta,
    Column("user_id", String(64), primary_key=True),
    Column("provider", String(32), primary_key=True),   # gigsim | upwork | github
    Column("ciphertext", Text, nullable=False),
    Column("expires_at", Float, nullable=True),
    Column("updated_at", Float, nullable=False),
)


def sync_url(component: str = "tokens") -> str:
    """Sync engine URL. On Postgres every component shares DATABASE_URL; on SQLite each sync
    component gets its own file so it never contends with the API's async connections."""
    url = os.getenv("DATABASE_URL", "sqlite:///data/processed/gigbid.sqlite")
    url = url.replace("+aiosqlite", "").replace("+asyncpg", "+psycopg")
    if url.startswith("sqlite"):
        return url.replace(".sqlite", f".{component}.sqlite")
    return url.replace("postgresql://", "postgresql+psycopg://").replace("postgres://", "postgresql+psycopg://")


@lru_cache(maxsize=4)
def _engine(url: str):
    if url.startswith("sqlite:///"):
        os.makedirs(os.path.dirname(url.removeprefix("sqlite:///")) or ".", exist_ok=True)
    e = create_engine(url, future=True, connect_args={"timeout": 30} if url.startswith("sqlite") else {})
    meta.create_all(e)
    return e


def _fernet() -> Fernet:
    key = os.getenv("TOKEN_ENC_KEY")
    if not key:
        if os.getenv("GIGBID_ENV", "dev") == "prod":
            raise RuntimeError("TOKEN_ENC_KEY must be set in production")
        key = "ZGV2LW9ubHkta2V5LWRvLW5vdC11c2UtaW4tcHJvZDE="  # dev-only; 32 url-safe bytes
    return Fernet(key.encode())


def put(user_id: str, provider: str, secret: dict, expires_at: float | None = None) -> None:
    ct = _fernet().encrypt(json.dumps(secret).encode()).decode()
    e = _engine(sync_url())
    with e.begin() as c:
        c.execute(tokens.delete().where(tokens.c.user_id == user_id, tokens.c.provider == provider))
        c.execute(tokens.insert().values(user_id=user_id, provider=provider, ciphertext=ct, expires_at=expires_at,
                                         updated_at=time.time()))


def get(user_id: str, provider: str) -> dict | None:
    e = _engine(sync_url())
    with e.connect() as c:
        row = c.execute(select(tokens.c.ciphertext).where(tokens.c.user_id == user_id,
                                                          tokens.c.provider == provider)).first()
    return json.loads(_fernet().decrypt(row[0].encode())) if row else None


def delete(user_id: str, provider: str) -> None:
    with _engine(sync_url()).begin() as c:
        c.execute(tokens.delete().where(tokens.c.user_id == user_id, tokens.c.provider == provider))


def connected(user_id: str) -> list[str]:
    with _engine(sync_url()).connect() as c:
        return [r[0] for r in c.execute(select(tokens.c.provider).where(tokens.c.user_id == user_id))]
