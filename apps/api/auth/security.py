"""Users, password hashing and session tokens (JWT, HS256)."""
from __future__ import annotations

import os
import time

import bcrypt
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from apps.api import db

SECRET = os.getenv("SESSION_SECRET", "dev-only-session-secret-change-me-in-prod-0123456789")
if os.getenv("GIGBID_ENV") == "prod" and SECRET.startswith("dev-only"):
    raise RuntimeError("SESSION_SECRET must be set in production")
bearer = HTTPBearer(auto_error=False)


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


def check_password(pw: str, h: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), h.encode())
    except ValueError:
        return False


def issue(user_id: str, ttl_s: int = 7 * 24 * 3600) -> str:
    now = int(time.time())
    return jwt.encode({"sub": user_id, "iat": now, "exp": now + ttl_s}, SECRET, algorithm="HS256")


async def current_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer)) -> db.User:
    token = cred.credentials if cred else None
    if not token:
        raise HTTPException(401, "not signed in")
    try:
        uid = jwt.decode(token, SECRET, algorithms=["HS256"])["sub"]
    except jwt.PyJWTError as e:
        raise HTTPException(401, "invalid session") from e
    async with db.Session() as s:
        u = await s.get(db.User, uid)
    if not u:
        raise HTTPException(401, "user not found")
    return u


def user_from_token(token: str) -> str:
    """For SSE (EventSource cannot send headers): token in a query parameter."""
    try:
        return jwt.decode(token, SECRET, algorithms=["HS256"])["sub"]
    except jwt.PyJWTError as e:
        raise HTTPException(401, "invalid session") from e
