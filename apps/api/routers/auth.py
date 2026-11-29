"""Sign-in, onboarding and connected marketplace accounts."""
from __future__ import annotations

import os
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from apps.api import db
from apps.api.auth import token_store, upwork_oauth
from apps.api.auth.security import check_password, current_user, hash_password, issue
from apps.api.schemas.models import AccountOut, LoginIn, OnboardingIn, RegisterIn, TokenOut, UserOut
from apps.api.services import services
from rag.ingest import tenant_store

router = APIRouter(prefix="/auth", tags=["auth"])


def user_out(u: db.User) -> UserOut:
    return UserOut(id=u.id, email=u.email, name=u.name, persona=u.persona, onboarded=bool(u.onboarded))


@router.post("/register", response_model=TokenOut)
async def register(body: RegisterIn):
    async with db.Session() as s:
        if await s.scalar(select(db.User).where(db.User.email == body.email.lower())):
            raise HTTPException(409, "email already registered")
        u = db.User(id=f"u{uuid.uuid4().hex[:10]}", email=body.email.lower(), name=body.name,
                    password_hash=hash_password(body.password))
        s.add(u)
        await s.commit()
    return TokenOut(token=issue(u.id), user=user_out(u))


@router.post("/login", response_model=TokenOut)
async def login(body: LoginIn):
    async with db.Session() as s:
        u = await s.scalar(select(db.User).where(db.User.email == body.email.lower()))
    if not u or not check_password(body.password, u.password_hash):
        raise HTTPException(401, "wrong email or password")
    return TokenOut(token=issue(u.id), user=user_out(u))


@router.get("/me", response_model=UserOut)
async def me(user: db.User = Depends(current_user)):
    return user_out(user)


@router.post("/onboarding", response_model=UserOut)
async def onboarding(body: OnboardingIn, user: db.User = Depends(current_user)):
    tenant_store.set_persona(user.id, body.persona)
    if body.connect_gigsim and body.persona:
        token_store.put(user.id, "gigsim", {"token": f"sim-{body.persona}"})
    await services.put_settings(user.id, body.settings.model_dump())
    async with db.Session() as s:
        u = await s.get(db.User, user.id)
        u.persona, u.onboarded = body.persona, 1
        await s.commit()
    return user_out(u)


@router.get("/accounts", response_model=list[AccountOut])
async def accounts(user: db.User = Depends(current_user)):
    have = set(token_store.connected(user.id))
    return [AccountOut(provider=p, connected=p in have) for p in ("gigsim", "upwork", "github")]


@router.delete("/accounts/{provider}", response_model=list[AccountOut])
async def disconnect(provider: str, user: db.User = Depends(current_user)):
    token_store.delete(user.id, provider)
    return await accounts(user)


@router.get("/upwork/start")
async def upwork_start(request: Request, user: db.User = Depends(current_user)) -> dict:
    redirect = os.getenv("UPWORK_REDIRECT_URI") or str(request.url_for("upwork_callback"))
    try:
        return {"authorize_url": await upwork_oauth.start(user.id, redirect)}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"could not reach Upwork's authorization server: {e}") from e


@router.get("/upwork/callback", name="upwork_callback")
async def upwork_callback(code: str, state: str):
    try:
        await upwork_oauth.callback(code, state)
    except PermissionError as e:
        raise HTTPException(400, str(e)) from e
    return RedirectResponse(os.getenv("WEB_URL", "/") + "/settings?connected=upwork")
