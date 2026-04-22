"""Tests for Phase 3: POST /users/me/avatar endpoint.

TDD: avatar upload with Supabase Storage mocked.
"""

import io
import uuid
from collections.abc import Callable
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User

USER_A = "550e8400-e29b-41d4-a716-446655440000"


def _patch_jwks(monkeypatch, jwks):
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _make_test_jpeg(width: int = 100, height: int = 100) -> bytes:
    """Create a small red JPEG image for testing."""
    img = Image.new("RGB", (width, height), color=(255, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    buf.seek(0)
    return buf.read()


def _make_test_png(width: int = 100, height: int = 100) -> bytes:
    """Create a small PNG image for testing."""
    img = Image.new("RGBA", (width, height), color=(0, 255, 0, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf.read()


def _make_test_gif(width: int = 100, height: int = 100) -> bytes:
    """Create a small GIF image for testing."""
    img = Image.new("P", (width, height), color=1)
    buf = io.BytesIO()
    img.save(buf, format="GIF")
    buf.seek(0)
    return buf.read()


def _mock_supabase_storage(monkeypatch) -> MagicMock:
    """Mock the Supabase client used in the avatar endpoint. Returns the mock upload fn."""
    mock_upload = MagicMock()
    mock_bucket = MagicMock()
    mock_bucket.upload = mock_upload

    mock_storage = MagicMock()
    mock_storage.from_ = MagicMock(return_value=mock_bucket)

    mock_client = MagicMock()
    mock_client.storage = mock_storage

    monkeypatch.setattr(
        "app.api.v1.avatar._get_supabase_client", lambda: mock_client
    )
    return mock_upload


# -- Test 6: valid JPEG upload -> 200, avatar_url returned ---------------------


async def test_avatar_upload_valid_jpeg(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
    db_session: AsyncSession,
) -> None:
    """POST /users/me/avatar with valid JPEG <= 5MB -> 200, avatar_url returned and DB updated."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)
    mock_upload = _mock_supabase_storage(monkeypatch)

    token = make_token(USER_A, "avatar@example.com")
    await client.post("/api/v1/users/me", headers=_auth(token))

    jpeg_data = _make_test_jpeg()
    resp = await client.post(
        "/api/v1/users/me/avatar",
        headers=_auth(token),
        files={"file": ("avatar.jpg", jpeg_data, "image/jpeg")},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert "avatar_url" in body["data"]
    assert USER_A in body["data"]["avatar_url"]

    # Verify upload was called
    mock_upload.assert_called_once()

    # Verify DB updated
    result = await db_session.execute(
        select(User).where(User.id == uuid.UUID(USER_A))
    )
    user = result.scalar_one()
    assert user.avatar_url is not None
    assert USER_A in user.avatar_url


# -- Test 7: file > 5MB -> 413 ------------------------------------------------


async def test_avatar_upload_too_large_returns_413(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /users/me/avatar with file > 5MB -> 413 file_too_large."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)
    _mock_supabase_storage(monkeypatch)

    token = make_token(USER_A, "large@example.com")
    await client.post("/api/v1/users/me", headers=_auth(token))

    # Create a payload larger than 5MB (just raw bytes, content_type is still jpeg)
    large_data = b"\x00" * (6 * 1024 * 1024)
    resp = await client.post(
        "/api/v1/users/me/avatar",
        headers=_auth(token),
        files={"file": ("big.jpg", large_data, "image/jpeg")},
    )

    assert resp.status_code == 413
    body = resp.json()
    assert body["detail"]["error"] == "file_too_large"


# -- Test 8: GIF -> 415 unsupported_type --------------------------------------


async def test_avatar_upload_gif_returns_415(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /users/me/avatar with image/gif -> 415 unsupported_type."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)
    _mock_supabase_storage(monkeypatch)

    token = make_token(USER_A, "gif@example.com")
    await client.post("/api/v1/users/me", headers=_auth(token))

    gif_data = _make_test_gif()
    resp = await client.post(
        "/api/v1/users/me/avatar",
        headers=_auth(token),
        files={"file": ("avatar.gif", gif_data, "image/gif")},
    )

    assert resp.status_code == 415
    body = resp.json()
    assert body["detail"]["error"] == "unsupported_type"


# -- Test 9: avatar stored at correct path ------------------------------------


async def test_avatar_stored_at_correct_path(
    client: AsyncClient,
    make_token: Callable[..., str],
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Supabase Storage upload is called with path avatars/{user_id}.jpg."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)
    mock_upload = _mock_supabase_storage(monkeypatch)

    token = make_token(USER_A, "path@example.com")
    await client.post("/api/v1/users/me", headers=_auth(token))

    jpeg_data = _make_test_jpeg()
    resp = await client.post(
        "/api/v1/users/me/avatar",
        headers=_auth(token),
        files={"file": ("avatar.jpg", jpeg_data, "image/jpeg")},
    )

    assert resp.status_code == 200

    # Assert storage path
    call_kwargs = mock_upload.call_args
    expected_path = f"avatars/{USER_A}.jpg"
    assert call_kwargs.kwargs.get("path") == expected_path or (
        len(call_kwargs.args) > 0 and call_kwargs.args[0] == expected_path
    ), f"Expected upload path {expected_path}, got {call_kwargs}"
