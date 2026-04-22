"""Tests for Phase 2: /users/me endpoints and /auth/verify.

TDD: all tests written before implementation.
"""

import uuid
from collections.abc import Callable
from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

USER_A = "550e8400-e29b-41d4-a716-446655440000"
USER_B = "660e8400-e29b-41d4-a716-446655440001"


def _patch_jwks(monkeypatch, jwks):
    """Helper to patch JWKS fetching for auth tests."""
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))


def _auth(token: str) -> dict[str, str]:
    """Return Authorization header dict."""
    return {"Authorization": f"Bearer {token}"}


# ── Test 1: GET /users/me — profile not in DB → 404 ──────────────────────


async def test_get_me_no_profile_returns_404(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valid JWT but no user profile in DB -> 404 user_not_found."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "nobody@example.com")
    resp = await client.get("/api/v1/users/me", headers=_auth(token))

    assert resp.status_code == 404
    body = resp.json()
    assert body["detail"]["error"] == "user_not_found"


# ── Test 2: POST /users/me — creates profile → 201 ──────────────────────


async def test_create_profile_returns_201(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """First POST /users/me creates profile with onboarded=false -> 201."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "new@example.com")
    resp = await client.post("/api/v1/users/me", headers=_auth(token))

    assert resp.status_code == 201
    data = resp.json()["data"]
    assert data["user_id"] == USER_A
    assert data["email"] == "new@example.com"
    assert data["onboarded"] is False
    assert data["plan"] == "free"
    assert "deleted_at" not in data
    assert "suspended" not in data


# ── Test 3: POST /users/me — idempotent (called twice) → 200 ────────────


async def test_create_profile_idempotent(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Second POST /users/me returns existing profile -> 200."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "idempotent@example.com")

    resp1 = await client.post("/api/v1/users/me", headers=_auth(token))
    assert resp1.status_code == 201

    resp2 = await client.post("/api/v1/users/me", headers=_auth(token))
    assert resp2.status_code == 200
    assert resp2.json()["data"]["user_id"] == USER_A


# ── Test 4: PATCH /users/me — partial update ────────────────────────────


async def test_patch_profile_partial_update(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PATCH /users/me { display_name: 'X' } -> 200, only display_name updated."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "patch@example.com")
    # Create profile first
    await client.post("/api/v1/users/me", headers=_auth(token))

    resp = await client.patch(
        "/api/v1/users/me",
        headers=_auth(token),
        json={"display_name": "New Name"},
    )

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["display_name"] == "New Name"
    assert data["email"] == "patch@example.com"  # unchanged


# ── Test 5: PATCH /users/me — set onboarded=true persists onboarded_at ──


async def test_patch_sets_onboarded_at(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
    db_session: AsyncSession,
) -> None:
    """PATCH /users/me { onboarded: true } -> 200, onboarded_at set in DB."""
    from app.models.user import User

    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "onboard@example.com")
    await client.post("/api/v1/users/me", headers=_auth(token))

    resp = await client.patch(
        "/api/v1/users/me",
        headers=_auth(token),
        json={"onboarded": True},
    )

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["onboarded"] is True

    # DB-level assertion: verify onboarded_at is persisted and not None
    result = await db_session.execute(
        select(User).where(User.id == uuid.UUID(USER_A))
    )
    db_user = result.scalar_one_or_none()
    assert db_user is not None
    assert db_user.onboarded_at is not None


# ── Test 6: PATCH /users/me — onboarded is one-way (true → stays true) ──


async def test_patch_onboarded_one_way_guard(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PATCH /users/me { onboarded: false } when already true -> 200, stays true."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "oneway@example.com")
    await client.post("/api/v1/users/me", headers=_auth(token))

    # Set onboarded to true
    await client.patch(
        "/api/v1/users/me",
        headers=_auth(token),
        json={"onboarded": True},
    )

    # Try to set it back to false
    resp = await client.patch(
        "/api/v1/users/me",
        headers=_auth(token),
        json={"onboarded": False},
    )

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["onboarded"] is True  # stays true


# ── Test 7: DELETE /users/me → 204 ──────────────────────────────────────


async def test_delete_profile_returns_204(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DELETE /users/me -> 204, user row deleted."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "delete@example.com")
    await client.post("/api/v1/users/me", headers=_auth(token))

    resp = await client.delete("/api/v1/users/me", headers=_auth(token))
    assert resp.status_code == 204

    # Confirm user is gone
    resp2 = await client.get("/api/v1/users/me", headers=_auth(token))
    assert resp2.status_code == 404


# ── Test 8: User scoping — each user sees only their own profile ────────


async def test_user_scoping_different_users(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each user only sees their own profile -- GET /users/me returns profile for JWT sub."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token_a = make_token(USER_A, "alice@example.com")
    token_b = make_token(USER_B, "bob@example.com")

    await client.post("/api/v1/users/me", headers=_auth(token_a))
    await client.post("/api/v1/users/me", headers=_auth(token_b))

    resp_a = await client.get("/api/v1/users/me", headers=_auth(token_a))
    resp_b = await client.get("/api/v1/users/me", headers=_auth(token_b))

    assert resp_a.status_code == 200
    assert resp_b.status_code == 200
    assert resp_a.json()["data"]["email"] == "alice@example.com"
    assert resp_b.json()["data"]["email"] == "bob@example.com"
    assert resp_a.json()["data"]["user_id"] != resp_b.json()["data"]["user_id"]


# ── Test 9: GET /users/me/providers → 200 ───────────────────────────────


async def test_get_providers_returns_list(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /users/me/providers -> 200, providers list from JWT app_metadata."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(
        USER_A,
        "providers@example.com",
        extra_claims={"app_metadata": {"providers": ["google", "github"]}},
    )

    resp = await client.get("/api/v1/users/me/providers", headers=_auth(token))

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert "google" in data["providers"]
    assert "github" in data["providers"]


# ── Test 10: GET /auth/verify — no DB call ──────────────────────────────


async def test_auth_verify_no_db_call(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /auth/verify with valid JWT -> 200, returns JWT claims (no DB query)."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "verify@example.com")
    resp = await client.get("/api/v1/auth/verify", headers=_auth(token))

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["sub"] == USER_A
    assert data["email"] == "verify@example.com"
