"""Settings, portfolio uploads, memory viewer and health."""
from __future__ import annotations

import os
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from agent import settings as cfg
from agent.memory import store as memory
from apps.api import db
from apps.api.auth.security import current_user
from apps.api.schemas.models import HealthOut, MemoryOut, PortfolioItemOut, SettingsModel
from apps.api.services import services
from rag.ingest import tenant_store
from rag.ingest.loaders import load_upload

router = APIRouter(tags=["settings"])
MAX_UPLOAD = 5 * 1024 * 1024


@router.get("/settings", response_model=SettingsModel)
async def get_settings(user: db.User = Depends(current_user)):
    return SettingsModel(**{k: v for k, v in (await services.get_settings(user.id)).items() if k in SettingsModel.model_fields})


@router.put("/settings", response_model=SettingsModel)
async def put_settings(body: SettingsModel, user: db.User = Depends(current_user)):
    return SettingsModel(**{k: v for k, v in (await services.put_settings(user.id, body.model_dump())).items()
                            if k in SettingsModel.model_fields})


@router.get("/portfolio", response_model=list[PortfolioItemOut])
async def portfolio(user: db.User = Depends(current_user)):
    return [PortfolioItemOut(id=i.id, type=i.type, title=i.title, source=i.source, outcome=i.outcome, date=i.date)
            for i in tenant_store.all_items(user.id)]


@router.post("/portfolio", response_model=PortfolioItemOut)
async def upload(file: UploadFile = File(...), item_type: str = Form("case_study"), title: str = Form(""),
                 outcome: str | None = Form(None), user: db.User = Depends(current_user)):
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "file too large (max 5 MB)")
    if not (file.filename or "").lower().endswith((".pdf", ".md", ".txt", ".markdown")):
        raise HTTPException(415, "upload a PDF, Markdown or text file")
    item = load_upload(user.id, file.filename or "upload.md", data, item_type=item_type, title=title,
                       outcome=outcome if outcome in {"won", "replied", "ignored"} else None, upload_id=uuid.uuid4().hex[:8])
    tenant_store.add_item(user.id, item)  # the Portfolio server re-indexes incrementally on its next query
    return PortfolioItemOut(id=item.id, type=item.type, title=item.title, source=item.source, outcome=item.outcome)


@router.delete("/portfolio/{item_id}", response_model=dict)
async def delete_item(item_id: str, user: db.User = Depends(current_user)):
    tenant_store.delete_item(user.id, item_id)
    return {"deleted": item_id}


@router.get("/memory", response_model=MemoryOut)
async def get_memory(user: db.User = Depends(current_user)):
    return MemoryOut(**await memory.list_memory(services.store, user.id))


@router.delete("/memory/{kind}/{key:path}", response_model=MemoryOut)
async def delete_memory(kind: str, key: str, user: db.User = Depends(current_user)):
    if kind not in {"style", "outcome"}:
        raise HTTPException(400, "kind must be style or outcome")
    await memory.delete_memory(services.store, user.id, kind, key)
    return MemoryOut(**await memory.list_memory(services.store, user.id))


@router.get("/health", response_model=HealthOut)
async def health():
    return HealthOut(ok=True, marketplace={}, profile=cfg.config()["profile"], mode=cfg.get("marketplace.mode"))


@router.get("/health/marketplace", response_model=HealthOut)
async def health_marketplace(user: db.User = Depends(current_user)):
    return HealthOut(ok=True, marketplace=await services.marketplace_health(user.id), profile=cfg.config()["profile"],
                     mode=os.getenv("MARKETPLACE_MODE", cfg.get("marketplace.mode")))
