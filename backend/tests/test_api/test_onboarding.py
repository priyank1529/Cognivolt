"""Tests for Phase 3: POST /users/me/onboarding endpoint.

TDD: tests written before implementation verification.
"""

import uuid
from collections.abc import Callable
from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.onboarding import OnboardingProgress
from app.models.user import User

USER_A = "550e8400-e29b-41d4-a716-446655440000"


def _patch_jwks(monkeypatch, jwks):
    """Helper to patch JWKS fetching for auth tests."""
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))


def _auth(token: str) -> dict[str, str]:
    """Return Authorization header dict."""
    return {"Authorization": f"Bearer {token}"}


# -- Test 1: profile step updates display_name --------------------------------


async def test_onboarding_profile_step_updates_display_name(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
    db_session: AsyncSession,
) -> None:
    """POST /users/me/onboarding { step: 'profile', data: { display_name: 'Alice' } }
    -> 200, display_name updated in DB."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "alice@example.com")
    # Create profile first
    await client.post("/api/v1/users/me", headers=_auth(token))

    resp = await client.post(
        "/api/v1/users/me/onboarding",
        headers=_auth(token),
        json={"step": "profile", "data": {"display_name": "Alice"}},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["data"]["step"] == "profile"
    assert body["data"]["status"] == "completed"

    # Verify DB
    result = await db_session.execute(
        select(User).where(User.id == uuid.UUID(USER_A))
    )
    user = result.scalar_one()
    assert user.display_name == "Alice"


# -- Test 2: interests step updates interests ----------------------------------


async def test_onboarding_interests_step_updates_interests(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
    db_session: AsyncSession,
) -> None:
    """POST /users/me/onboarding { step: 'interests', data: { interests: [...] } }
    -> 200, interests updated in DB."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "interests@example.com")
    await client.post("/api/v1/users/me", headers=_auth(token))

    resp = await client.post(
        "/api/v1/users/me/onboarding",
        headers=_auth(token),
        json={"step": "interests", "data": {"interests": ["AI", "Python", "Music"]}},
    )

    assert resp.status_code == 200

    # Verify DB
    result = await db_session.execute(
        select(User).where(User.id == uuid.UUID(USER_A))
    )
    user = result.scalar_one()
    assert set(user.interests) == {"AI", "Python", "Music"}


# -- Test 3: complete step sets onboarded=true ---------------------------------


async def test_onboarding_complete_step_sets_onboarded(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
    db_session: AsyncSession,
) -> None:
    """POST /users/me/onboarding { step: 'complete' }
    -> 200, onboarded=true and onboarded_at set in DB."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "complete@example.com")
    await client.post("/api/v1/users/me", headers=_auth(token))

    resp = await client.post(
        "/api/v1/users/me/onboarding",
        headers=_auth(token),
        json={"step": "complete"},
    )

    assert resp.status_code == 200

    # Verify DB
    result = await db_session.execute(
        select(User).where(User.id == uuid.UUID(USER_A))
    )
    user = result.scalar_one()
    assert user.onboarded is True
    assert user.onboarded_at is not None


# -- Test 4: same step twice is idempotent -------------------------------------


async def test_onboarding_step_idempotent(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
    db_session: AsyncSession,
) -> None:
    """Calling the same step twice -> 200 both times, single row in onboarding_progress."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "idempotent@example.com")
    await client.post("/api/v1/users/me", headers=_auth(token))

    payload = {"step": "profile", "data": {"display_name": "First"}}

    resp1 = await client.post(
        "/api/v1/users/me/onboarding", headers=_auth(token), json=payload
    )
    assert resp1.status_code == 200

    # Call again with updated data
    payload["data"] = {"display_name": "Second"}
    resp2 = await client.post(
        "/api/v1/users/me/onboarding", headers=_auth(token), json=payload
    )
    assert resp2.status_code == 200

    # Verify only one row exists
    result = await db_session.execute(
        select(func.count())
        .select_from(OnboardingProgress)
        .where(
            OnboardingProgress.user_id == uuid.UUID(USER_A),
            OnboardingProgress.step == "profile",
        )
    )
    count = result.scalar_one()
    assert count == 1


# -- Test 5: invalid step returns 400 -----------------------------------------


async def test_onboarding_invalid_step_returns_400(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /users/me/onboarding { step: 'bogus' } -> 400 invalid_step."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "invalid@example.com")
    await client.post("/api/v1/users/me", headers=_auth(token))

    resp = await client.post(
        "/api/v1/users/me/onboarding",
        headers=_auth(token),
        json={"step": "bogus"},
    )

    assert resp.status_code == 400
    body = resp.json()
    assert body["detail"]["error"] == "invalid_step"
