"""Admin endpoint tests (TDD — Phase 4).

Tests for:
- GET /api/v1/admin/users (service_role only, paginated)
- POST /api/v1/admin/users/{id}/suspend (service_role only, blocks user)
"""

from collections.abc import Callable
from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient

USER_1 = "550e8400-e29b-41d4-a716-446655440000"
USER_2 = "660e8400-e29b-41d4-a716-446655440001"


async def test_admin_list_users_authenticated_role_forbidden(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /admin/users with 'authenticated' role -> 403 insufficient_role."""
    _, jwks = rsa_key_pair
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))

    token = make_token(USER_1, "regular@example.com", role="authenticated")
    resp = await client.get(
        "/api/v1/admin/users",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 403
    detail = resp.json().get("detail", {})
    assert detail.get("error") == "insufficient_role"


async def test_admin_list_users_service_role_succeeds(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /admin/users with service_role JWT -> 200, paginated list."""
    _, jwks = rsa_key_pair
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))

    # First create a user so the list is non-empty
    user_token = make_token(USER_1, "user1@example.com")
    await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {user_token}"})

    # Now list as admin
    admin_token = make_token(USER_1, "admin@example.com", role="service_role")
    resp = await client.get(
        "/api/v1/admin/users",
        headers={"Authorization": f"Bearer {admin_token}"},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert "data" in body
    assert "total" in body
    assert "page" in body
    assert "page_size" in body
    assert isinstance(body["data"], list)
    assert body["total"] >= 1


async def test_admin_suspend_user_blocks_subsequent_requests(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /admin/users/{id}/suspend -> 200; subsequent user request -> 403 account_suspended."""
    _, jwks = rsa_key_pair
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))

    # Create user first
    user_token = make_token(USER_2, "tosuspend@example.com")
    resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {user_token}"})
    assert resp.status_code == 200

    # Admin suspends the user
    admin_token = make_token(USER_1, "admin@example.com", role="service_role")
    resp = await client.post(
        f"/api/v1/admin/users/{USER_2}/suspend",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp.status_code == 200

    # Suspended user tries to access their profile -> 403
    resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {user_token}"})
    assert resp.status_code == 403
    assert resp.json().get("detail", {}).get("error") == "account_suspended"
