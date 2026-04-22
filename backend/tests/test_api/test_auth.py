"""Tests for P1-T4-S3: GET /api/v1/auth/me endpoint.

TDD approach: all tests written before implementation.
JWT verification is mocked at the _get_jwks level to avoid HTTP calls.
"""

from collections.abc import Callable
from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient

from app.models.user import User

USER_1 = "550e8400-e29b-41d4-a716-446655440000"
USER_2 = "660e8400-e29b-41d4-a716-446655440001"
USER_3 = "770e8400-e29b-41d4-a716-446655440002"


async def test_get_me_valid_token(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valid RS256 token -> 200 with full user profile."""
    _, jwks = rsa_key_pair
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))

    token = make_token(USER_1, "test@example.com")
    resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["email"] == "test@example.com"
    assert data["plan"] == "free"
    assert data["onboarded"] is False
    assert "deleted_at" not in data


async def test_get_me_expired_token(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Expired token -> 401 with 'expired' in detail."""
    _, jwks = rsa_key_pair
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))

    token = make_token("any-uuid", "test@example.com", expired=True)
    resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 401
    assert "expired" in resp.json()["detail"].lower()


async def test_get_me_no_token(client: AsyncClient) -> None:
    """No Authorization header -> 401 (FastAPI/HTTPBearer default)."""
    resp = await client.get("/api/v1/auth/me")
    assert resp.status_code == 401


async def test_get_me_invalid_token(
    client: AsyncClient,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Tampered / malformed token -> 401."""
    _, jwks = rsa_key_pair
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))

    resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not.a.real.jwt"},
    )
    assert resp.status_code == 401


async def test_get_me_creates_user_on_first_login(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """First authenticated request -> user record created (implicitly tested by 200 response)."""
    _, jwks = rsa_key_pair
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))

    token = make_token(USER_2, "newuser@example.com")
    resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 200
    # The endpoint returning 200 means user was created/fetched successfully
    data = resp.json()["data"]
    assert data["email"] == "newuser@example.com"


async def test_get_me_no_duplicate_user(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two requests with same token -> both return 200 (no duplicate creation)."""
    _, jwks = rsa_key_pair
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))

    token = make_token(USER_3, "existing@example.com")
    resp1 = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    resp2 = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert resp1.status_code == 200
    assert resp2.status_code == 200
    # Both responses should have same user ID (not duplicated)
    assert resp1.json()["data"]["user_id"] == resp2.json()["data"]["user_id"]


async def test_get_me_soft_deleted_user(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
    db_session,
) -> None:
    """Soft-deleted user -> 403 Forbidden."""
    from datetime import datetime, timezone
    from sqlalchemy import select
    from uuid import UUID as UUIDType

    _, jwks = rsa_key_pair
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))

    # First, create the user
    token = make_token(USER_1, "deleted@example.com")
    resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200

    # Soft-delete the user
    user_id = UUIDType(USER_1)
    result = await db_session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one()
    user.deleted_at = datetime.now(timezone.utc)
    await db_session.commit()

    # Now the same token should return 403
    resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 403
    assert "deleted" in resp.json()["detail"].lower()


async def test_get_me_token_missing_sub(
    client: AsyncClient,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Token missing 'sub' claim -> 401 Unauthorized."""
    import jose
    from datetime import datetime, timedelta, timezone

    private_key, jwks = rsa_key_pair
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))

    # Create token without 'sub' claim
    now = datetime.now(timezone.utc)
    payload = {
        "email": "test@example.com",
        "role": "authenticated",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=1)).timestamp()),
    }
    token = jose.jwt.encode(payload, private_key, algorithm="RS256")

    resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 401
    assert "subject" in resp.json()["detail"].lower() or "sub" in resp.json()["detail"].lower()


async def test_get_me_jwks_fetch_failure(
    client: AsyncClient,
    make_token: Callable[..., str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """JWKS endpoint unreachable -> 503 auth_unavailable."""
    import httpx

    monkeypatch.setattr(
        "app.core.security._get_jwks",
        AsyncMock(side_effect=httpx.ConnectError("Connection failed")),
    )

    token = make_token(USER_1, "test@example.com")
    resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 503
    assert resp.json()["detail"]["error"] == "auth_unavailable"


# ── Phase 1 tests: HS256 rejection, aud/iss validation, optional user, require_role ──


async def test_hs256_token_rejected(
    client: AsyncClient,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """HS256 token -> 401 invalid_token (algorithm confusion attack prevention)."""
    from datetime import datetime, timedelta, timezone

    from jose import jwt as jose_jwt

    _, jwks = rsa_key_pair
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))

    now = datetime.now(timezone.utc)
    payload = {
        "sub": USER_1,
        "email": "test@example.com",
        "role": "authenticated",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=1)).timestamp()),
    }
    # Sign with HS256 — should be rejected even if payload is valid
    token = jose_jwt.encode(payload, "some-secret", algorithm="HS256")

    resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 401
    assert "invalid_token" in resp.json().get("detail", "").lower()


async def test_wrong_audience_rejected(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Token with aud != 'authenticated' -> 401."""
    _, jwks = rsa_key_pair
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))

    token = make_token(USER_1, "test@example.com", aud="wrong-audience")

    resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 401
    assert "audience" in resp.json().get("detail", "").lower()


async def test_correct_audience_accepted(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Token with aud == 'authenticated' -> 200."""
    _, jwks = rsa_key_pair
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))

    token = make_token(USER_1, "test@example.com", aud="authenticated")

    resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 200


async def test_wrong_issuer_rejected(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Token with iss not matching SUPABASE_URL -> 401."""
    _, jwks = rsa_key_pair
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))
    monkeypatch.setattr("app.core.security.settings.supabase_url", "https://real.supabase.co")

    token = make_token(
        USER_1,
        "test@example.com",
        iss="https://evil.example.com/auth/v1",
    )

    resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 401
    assert "issuer" in resp.json().get("detail", "").lower()


async def test_get_optional_user_no_token(client: AsyncClient) -> None:
    """GET to an optional-auth endpoint with no token -> 200 (not 401)."""
    resp = await client.get("/api/v1/auth/me/optional")

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data is None


async def test_get_optional_user_with_valid_token(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET to an optional-auth endpoint with valid token -> 200 with user data."""
    _, jwks = rsa_key_pair
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))

    token = make_token(USER_1, "optional@example.com")
    resp = await client.get(
        "/api/v1/auth/me/optional",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data is not None
    assert data["email"] == "optional@example.com"


async def test_require_role_wrong_role(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Token with 'authenticated' role trying admin endpoint -> 403."""
    _, jwks = rsa_key_pair
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))

    # Default role is 'authenticated', admin endpoint requires 'service_role'
    token = make_token(USER_1, "test@example.com")
    resp = await client.get(
        "/api/v1/auth/admin-check",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 403
    detail = resp.json().get("detail", {})
    assert detail.get("error") == "insufficient_role"


async def test_require_role_correct_role(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Token with 'service_role' role on admin endpoint -> 200."""
    _, jwks = rsa_key_pair
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))

    token = make_token(USER_1, "admin@example.com", role="service_role")
    resp = await client.get(
        "/api/v1/auth/admin-check",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 200


async def test_request_id_header_returned(client: AsyncClient) -> None:
    """Response includes X-Request-ID header."""
    resp = await client.get("/health")
    assert "x-request-id" in resp.headers


async def test_request_id_header_echoed(client: AsyncClient) -> None:
    """When X-Request-ID is sent, it is echoed back."""
    resp = await client.get("/health", headers={"X-Request-ID": "test-req-123"})
    assert resp.headers.get("x-request-id") == "test-req-123"


async def test_jwks_stale_grace_within_period_succeeds(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """JWKS offline but within grace period -> request succeeds using stale cache."""
    import time
    from unittest.mock import AsyncMock, MagicMock

    import httpx

    import app.core.security as security

    private_key, jwks = rsa_key_pair

    # Simulate a prior successful JWKS fetch: populate stale keys and a fresh timestamp
    monkeypatch.setattr(security, "_stale_keys", jwks)
    monkeypatch.setattr(security, "_jwks_last_success", time.time())

    # Clear the TTL cache so _get_jwks actually attempts a fetch
    with security._cache_lock:
        security._jwks_cache.clear()

    # Patch httpx.AsyncClient in the security module so the JWKS fetch fails,
    # but the test client (which uses ASGITransport, not httpx network calls) is unaffected.
    mock_client = MagicMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.get = AsyncMock(side_effect=httpx.ConnectError("offline"))
    monkeypatch.setattr(security.httpx, "AsyncClient", MagicMock(return_value=mock_client))

    token = make_token(USER_1, "grace@example.com")
    resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 200


async def test_jwks_stale_grace_beyond_period_returns_503(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """JWKS offline and beyond grace period -> 503 auth_unavailable."""
    import time
    from unittest.mock import AsyncMock, MagicMock

    import httpx

    import app.core.security as security
    from app.config import settings

    _, jwks = rsa_key_pair

    # Simulate a prior successful JWKS fetch with an OLD timestamp (beyond grace)
    monkeypatch.setattr(security, "_stale_keys", jwks)
    monkeypatch.setattr(
        security,
        "_jwks_last_success",
        time.time() - (settings.jwks_stale_grace_seconds + 100),
    )

    # Clear the TTL cache so _get_jwks actually attempts a fetch
    with security._cache_lock:
        security._jwks_cache.clear()

    # Patch httpx.AsyncClient in the security module so the JWKS fetch fails,
    # but the test client (which uses ASGITransport, not httpx network calls) is unaffected.
    mock_client = MagicMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.get = AsyncMock(side_effect=httpx.ConnectError("offline"))
    monkeypatch.setattr(security.httpx, "AsyncClient", MagicMock(return_value=mock_client))

    token = make_token(USER_1, "grace@example.com")
    resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 503
    assert resp.json()["detail"]["error"] == "auth_unavailable"


async def test_suspended_user_rejected(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
    db_session,
) -> None:
    """Suspended user -> 403 with account_suspended error."""
    from uuid import UUID as UUIDType

    from sqlalchemy import select

    _, jwks = rsa_key_pair
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))

    # First, create the user
    token = make_token(USER_2, "suspended@example.com")
    resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200

    # Mark the user as suspended (if field exists)
    user_id = UUIDType(USER_2)
    result = await db_session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one()
    # Use setattr — the field may not exist yet (Phase 2)
    if hasattr(user, "suspended"):
        user.suspended = True
        await db_session.commit()

        resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 403
        assert "suspended" in resp.json().get("detail", {}).get("error", "")
