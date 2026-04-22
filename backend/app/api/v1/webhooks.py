"""Supabase webhook handlers — HMAC-verified, no JWT auth."""

import json
import uuid

from fastapi import APIRouter, Request

from app.config import settings
from app.core.webhook import verify_webhook_signature
from app.dependencies import DbSession
from app.repositories.user import UserRepository

router = APIRouter(tags=["webhooks"])


@router.post("/auth/user-created")
async def webhook_user_created(request: Request, db: DbSession) -> dict:
    """Handle Supabase user-created webhook. Creates local user profile."""
    body = await verify_webhook_signature(request, settings.supabase_webhook_secret)
    event = json.loads(body)

    record = event.get("record", {})
    user_id = record.get("id")
    email = record.get("email", "")

    if not user_id:
        return {"status": "ignored", "reason": "no user_id"}

    user_repo = UserRepository(db)
    _, created = await user_repo.upsert(uuid.UUID(user_id), email)
    return {"status": "created" if created else "exists"}


@router.post("/auth/user-deleted")
async def webhook_user_deleted(request: Request, db: DbSession) -> dict:
    """Handle Supabase user-deleted webhook. Removes local user profile."""
    body = await verify_webhook_signature(request, settings.supabase_webhook_secret)
    event = json.loads(body)

    record = event.get("record", {})
    user_id = record.get("id")

    if not user_id:
        return {"status": "ignored"}

    user_repo = UserRepository(db)
    user = await user_repo.get_by_id(uuid.UUID(user_id))
    if user:
        await user_repo.delete(user)
    return {"status": "deleted"}
