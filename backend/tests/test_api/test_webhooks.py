"""Webhook handler tests (TDD — Phase 4).

Tests for:
- POST /webhooks/auth/user-created (HMAC verification, idempotency)
- POST /webhooks/auth/user-deleted (HMAC verification, user removal)
- Auth failure structured logging (request_id, error_code, no email)
"""

import hashlib
import hmac
import json
import time
from collections.abc import Callable
from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient

from app.config import settings

USER_1 = "550e8400-e29b-41d4-a716-446655440000"
USER_2 = "660e8400-e29b-41d4-a716-446655440001"

WEBHOOK_SECRET = "test-webhook-secret-for-hmac"


def _sign_webhook(payload: dict, secret: str, webhook_id: str = "test-id") -> dict:
    """Generate valid Supabase webhook headers with HMAC-SHA256 signature."""
    body = json.dumps(payload)
    timestamp = str(int(time.time()))
    signed_content = f"{webhook_id}.{timestamp}.{body}"
    signature = hmac.new(
        secret.encode(),
        signed_content.encode(),
        hashlib.sha256,
    ).hexdigest()
    return {
        "webhook-id": webhook_id,
        "webhook-timestamp": timestamp,
        "webhook-signature": f"v1,{signature}",
        "content-type": "application/json",
    }


@pytest.fixture(autouse=True)
def _set_webhook_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    """Set a known webhook secret for all tests in this module."""
    monkeypatch.setattr(settings, "supabase_webhook_secret", WEBHOOK_SECRET)


async def test_webhook_invalid_hmac_returns_401(
    client: AsyncClient,
) -> None:
    """POST /webhooks/auth/user-created with invalid HMAC -> 401."""
    payload = {"record": {"id": USER_1, "email": "webhook@example.com"}}
    headers = {
        "webhook-id": "test-id",
        "webhook-timestamp": str(int(time.time())),
        "webhook-signature": "v1,invalid_signature_here",
        "content-type": "application/json",
    }

    resp = await client.post(
        "/api/v1/webhooks/auth/user-created",
        content=json.dumps(payload),
        headers=headers,
    )

    assert resp.status_code == 401
    assert "invalid_signature" in resp.json().get("detail", {}).get("error", "")


async def test_webhook_user_created_creates_profile(
    client: AsyncClient,
    db_session,
) -> None:
    """POST /webhooks/auth/user-created valid HMAC, no existing user -> 200, user row created."""
    from uuid import UUID

    from sqlalchemy import select

    from app.models.user import User

    payload = {"record": {"id": USER_1, "email": "webhook@example.com"}}
    headers = _sign_webhook(payload, WEBHOOK_SECRET)

    resp = await client.post(
        "/api/v1/webhooks/auth/user-created",
        content=json.dumps(payload),
        headers=headers,
    )

    assert resp.status_code == 200
    assert resp.json()["status"] == "created"

    # Verify user exists in DB
    result = await db_session.execute(select(User).where(User.id == UUID(USER_1)))
    user = result.scalar_one_or_none()
    assert user is not None
    assert user.email == "webhook@example.com"


async def test_webhook_user_created_idempotent(
    client: AsyncClient,
) -> None:
    """POST /webhooks/auth/user-created valid HMAC, user already exists -> 200, no-op."""
    payload = {"record": {"id": USER_1, "email": "webhook@example.com"}}
    headers = _sign_webhook(payload, WEBHOOK_SECRET)

    # Create user first time
    resp1 = await client.post(
        "/api/v1/webhooks/auth/user-created",
        content=json.dumps(payload),
        headers=headers,
    )
    assert resp1.status_code == 200
    assert resp1.json()["status"] == "created"

    # Second call — idempotent
    headers2 = _sign_webhook(payload, WEBHOOK_SECRET)
    resp2 = await client.post(
        "/api/v1/webhooks/auth/user-created",
        content=json.dumps(payload),
        headers=headers2,
    )
    assert resp2.status_code == 200
    assert resp2.json()["status"] == "exists"


async def test_webhook_user_deleted_removes_user(
    client: AsyncClient,
    db_session,
) -> None:
    """POST /webhooks/auth/user-deleted valid HMAC -> 200, user row deleted."""
    from uuid import UUID

    from sqlalchemy import select

    from app.models.user import User

    # First create a user via webhook
    create_payload = {"record": {"id": USER_2, "email": "todelete@example.com"}}
    headers = _sign_webhook(create_payload, WEBHOOK_SECRET)
    resp = await client.post(
        "/api/v1/webhooks/auth/user-created",
        content=json.dumps(create_payload),
        headers=headers,
    )
    assert resp.status_code == 200

    # Now delete via webhook
    delete_payload = {"record": {"id": USER_2}}
    headers = _sign_webhook(delete_payload, WEBHOOK_SECRET)
    resp = await client.post(
        "/api/v1/webhooks/auth/user-deleted",
        content=json.dumps(delete_payload),
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "deleted"

    # Verify user is gone from DB
    result = await db_session.execute(select(User).where(User.id == UUID(USER_2)))
    user = result.scalar_one_or_none()
    assert user is None


async def test_auth_failure_log_contains_request_id(
    client: AsyncClient,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
) -> None:
    """Auth failure log includes request_id, error_code, path — but NO email."""
    _, jwks = rsa_key_pair
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))

    resp = await client.get(
        "/api/v1/auth/me",
        headers={
            "Authorization": "Bearer invalid.jwt.token",
            "X-Request-ID": "test-req-abc123",
        },
    )

    assert resp.status_code == 401

    # Capture structured log output
    captured = capsys.readouterr()
    log_output = captured.out + captured.err

    # Log should contain request_id and error_code
    assert "test-req-abc123" in log_output
    assert "auth_failure" in log_output
    # Log must NOT contain email
    assert "test@example.com" not in log_output
