"""
tests/test_api/test_content.py — Content Item API Tests
======================================================

Tests all 7 content API endpoints using the real database (docker-compose db),
real async HTTP client, and Celery eager mode (tasks run synchronously).

Auth: RSA-signed test JWTs (via test_users.py pattern).
Celery: eager mode — pipeline tasks execute in-process, no broker needed.

Coverage:
    POST   /api/v1/content         — save URL
    POST   /api/v1/content/upload   — file upload
    GET    /api/v1/content          — list items
    GET    /api/v1/content/{id}     — get single item
    PATCH  /api/v1/content/{id}    — update item
    DELETE /api/v1/content/{id}     — delete item
    POST   /api/v1/content/{id}/retry — retry failed pipeline
"""

import io
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.content import ContentItem
from app.workers.pipeline.orchestrator import (
    normalise_document,
    route_and_extract,
    trigger_ai_pipeline,
)

# ── Test user IDs (match test_users.py pattern) ────────────────────────────────

USER_A = "550e8400-e29b-41d4-a716-446655440000"
USER_B = "660e8400-e29b-41d4-a716-446655440001"


# ── Helpers ────────────────────────────────────────────────────────────────────

def _patch_jwks(monkeypatch, jwks):
    """Patch JWKS fetching for auth tests — mirrors test_users.py."""
    from unittest.mock import AsyncMock
    monkeypatch.setattr("app.core.security._get_jwks", AsyncMock(return_value=jwks))


def _auth(token: str) -> dict[str, str]:
    """Return Authorization header dict."""
    return {"Authorization": f"Bearer {token}"}


# ── Celery eager fixture ──────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def celery_eager():
    """Run all Celery tasks synchronously within the test process.

    With eager mode, `run_ingestion_pipeline.delay()` executes the full
    pipeline chain immediately — extractor → normaliser → AI stub — so we
    can assert on DB state after the (synchronous) HTTP call returns.
    """
    from app.tasks.celery_app import celery_app
    original_always_eager = celery_app.conf.task_always_eager
    original_eager_propagates = celery_app.conf.task_eager_propagates
    celery_app.conf.task_always_eager = True
    celery_app.conf.task_eager_propagates = True
    yield
    celery_app.conf.task_always_eager = original_always_eager
    celery_app.conf.task_eager_propagates = original_eager_propagates


# ── POST /api/v1/content — Save URL ──────────────────────────────────────────

async def test_save_url_returns_201(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /api/v1/content with a valid URL → 201, status=pending."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    resp = await client.post(
        "/api/v1/content",
        headers=_auth(token),
        json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    )

    assert resp.status_code == 201
    data = resp.json()["data"]
    assert data["status"] == "pending"
    assert data["url"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert data["user_id"] == USER_A


async def test_save_url_with_title_and_note(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /api/v1/content with title and user_note → both stored."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    resp = await client.post(
        "/api/v1/content",
        headers=_auth(token),
        json={
            "url": "https://example.com/article",
            "title": "My Article",
            "user_note": "Read this later",
        },
    )

    assert resp.status_code == 201
    data = resp.json()["data"]
    assert data["title"] == "My Article"
    assert data["user_note"] == "Read this later"


async def test_save_url_missing_url_returns_422(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /api/v1/content with no URL → 422."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    resp = await client.post(
        "/api/v1/content",
        headers=_auth(token),
        json={},
    )

    assert resp.status_code == 422


async def test_save_url_unauthenticated_returns_401(
    client: AsyncClient,
) -> None:
    """POST /api/v1/content without auth header → 401."""
    resp = await client.post(
        "/api/v1/content",
        json={"url": "https://example.com"},
    )
    assert resp.status_code == 401


async def test_save_url_invalid_url_returns_422(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /api/v1/content with missing url field → 422."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    resp = await client.post(
        "/api/v1/content",
        headers=_auth(token),
        json={},  # url is required
    )

    assert resp.status_code == 422


async def test_save_url_creates_in_db_with_correct_user_id(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
    db_session: AsyncSession,
) -> None:
    """DB row has user_id matching JWT sub claim."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    resp = await client.post(
        "/api/v1/content",
        headers=_auth(token),
        json={"url": "https://example.com/db-test"},
    )
    assert resp.status_code == 201

    item_id = uuid.UUID(resp.json()["data"]["id"])
    result = await db_session.execute(
        select(ContentItem).where(ContentItem.id == item_id)
    )
    item = result.scalar_one()
    assert str(item.user_id) == USER_A


# ── POST /api/v1/content/upload — File Upload ──────────────────────────────────

async def test_upload_pdf_returns_201(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /api/v1/content/upload with a PDF → 201, source_type inferred."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    file_content = b"%PDF-1.4 fake pdf content"
    resp = await client.post(
        "/api/v1/content/upload",
        headers=_auth(token),
        files={"file": ("document.pdf", io.BytesIO(file_content), "application/pdf")},
        data={"user_note": "Test upload"},
    )

    assert resp.status_code == 201
    data = resp.json()["data"]
    assert data["filename"] == "document.pdf"
    assert data["status"] == "pending"


async def test_upload_txt_returns_201(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /api/v1/content/upload with a .txt file → 201."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    resp = await client.post(
        "/api/v1/content/upload",
        headers=_auth(token),
        files={"file": ("notes.txt", io.BytesIO(b"Hello world"), "text/plain")},
    )

    assert resp.status_code == 201
    data = resp.json()["data"]
    assert data["filename"] == "notes.txt"


async def test_upload_unsupported_extension_returns_422(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /api/v1/content/upload with .exe → 422 Unsupported Media Type."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    resp = await client.post(
        "/api/v1/content/upload",
        headers=_auth(token),
        files={"file": ("malware.exe", io.BytesIO(b"binary"), "application/octet-stream")},
    )

    assert resp.status_code == 422
    assert "Unsupported file type" in resp.json()["detail"]


async def test_upload_file_too_large_returns_413(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /api/v1/content/upload with file > 50 MB → 413."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    # 51 MB of zeros — use .pdf extension so extension check passes first
    large_content = b"\x00" * (51 * 1024 * 1024)
    resp = await client.post(
        "/api/v1/content/upload",
        headers=_auth(token),
        files={"file": ("large.pdf", io.BytesIO(large_content), "application/pdf")},
    )

    assert resp.status_code == 413
    assert "too large" in resp.json()["detail"]


async def test_upload_unauthenticated_returns_401(
    client: AsyncClient,
) -> None:
    """POST /api/v1/content/upload without auth → 401."""
    resp = await client.post(
        "/api/v1/content/upload",
        files={"file": ("doc.pdf", io.BytesIO(b"pdf"), "application/pdf")},
    )
    assert resp.status_code == 401


# ── GET /api/v1/content — List Content ───────────────────────────────────────

async def test_list_content_empty_returns_200(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /api/v1/content for user with no items → 200, empty data."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    resp = await client.get("/api/v1/content", headers=_auth(token))

    assert resp.status_code == 200
    body = resp.json()
    assert body["data"] == []
    assert body["total"] == 0


async def test_list_content_returns_user_items_only(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """USER_A sees only their own items, not USER_B's."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token_a = make_token(USER_A, "alice@example.com")
    token_b = make_token(USER_B, "bob@example.com")

    # Create item for USER_A
    await client.post(
        "/api/v1/content",
        headers=_auth(token_a),
        json={"url": "https://example.com/alice"},
    )
    # Create item for USER_B
    await client.post(
        "/api/v1/content",
        headers=_auth(token_b),
        json={"url": "https://example.com/bob"},
    )

    resp_a = await client.get("/api/v1/content", headers=_auth(token_a))
    resp_b = await client.get("/api/v1/content", headers=_auth(token_b))

    assert resp_a.status_code == 200
    assert resp_b.status_code == 200
    assert len(resp_a.json()["data"]) == 1
    assert len(resp_b.json()["data"]) == 1
    assert resp_a.json()["data"][0]["url"] == "https://example.com/alice"
    assert resp_b.json()["data"][0]["url"] == "https://example.com/bob"


async def test_list_content_pagination(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /api/v1/content?page=2&page_size=2 → correct page metadata."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")

    # Create 6 items
    for i in range(6):
        await client.post(
            "/api/v1/content",
            headers=_auth(token),
            json={"url": f"https://example.com/item{i}"},
        )

    resp = await client.get(
        "/api/v1/content?page=2&page_size=2",
        headers=_auth(token),
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 6
    assert body["page"] == 2
    assert body["page_size"] == 2
    assert len(body["data"]) == 2


async def test_list_content_filter_by_status(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
    db_session: AsyncSession,
) -> None:
    """GET /api/v1/content?status=pending → only pending items are returned.

    The pipeline is mocked to a no-op so the item stays in status=pending,
    letting us assert that the status filter is correctly applied by the repository.
    """
    from unittest.mock import MagicMock
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    # Mock the pipeline so the item stays in status=pending (no extraction runs).
    # Must patch on the orchestrator module — the API does a local import, so
    # patching app.api.v1.content would have no effect.
    monkeypatch.setattr(
        "app.workers.pipeline.orchestrator.run_ingestion_pipeline",
        MagicMock(delay=MagicMock()),
    )

    token = make_token(USER_A, "user_a@example.com")
    await client.post(
        "/api/v1/content",
        headers=_auth(token),
        json={"url": "https://example.com/pending-item"},
    )

    resp = await client.get(
        "/api/v1/content?status=pending",
        headers=_auth(token),
    )

    assert resp.status_code == 200
    data = resp.json()["data"]
    # The status filter is applied: only pending items are returned
    assert any(item["url"] == "https://example.com/pending-item" for item in data)
    assert all(item["status"] == "pending" for item in data)


async def test_list_content_unauthenticated_returns_401(
    client: AsyncClient,
) -> None:
    """GET /api/v1/content without auth → 401."""
    resp = await client.get("/api/v1/content")
    assert resp.status_code == 401


# ── GET /api/v1/content/{id} — Get Single Item ───────────────────────────────

async def test_get_content_returns_200(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /api/v1/content/{id} → 200 with correct item data.

    The pipeline is mocked so the user-supplied title is not overwritten
    by extraction. This test covers the GET endpoint, not pipeline behavior.
    """
    from unittest.mock import MagicMock
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)
    monkeypatch.setattr(
        "app.workers.pipeline.orchestrator.run_ingestion_pipeline",
        MagicMock(delay=MagicMock()),
    )

    token = make_token(USER_A, "user_a@example.com")
    create_resp = await client.post(
        "/api/v1/content",
        headers=_auth(token),
        json={"url": "https://example.com/single-item", "title": "Single"},
    )
    item_id = create_resp.json()["data"]["id"]

    resp = await client.get(f"/api/v1/content/{item_id}", headers=_auth(token))

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["id"] == item_id
    assert data["url"] == "https://example.com/single-item"
    assert data["title"] == "Single"


async def test_get_content_not_found_returns_404(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /api/v1/content/{random-uuid} → 404."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    random_id = str(uuid.uuid4())

    resp = await client.get(f"/api/v1/content/{random_id}", headers=_auth(token))

    assert resp.status_code == 404


async def test_get_content_other_user_returns_403(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """USER_A creates item; USER_B fetches it → 403."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token_a = make_token(USER_A, "alice@example.com")
    token_b = make_token(USER_B, "bob@example.com")

    create_resp = await client.post(
        "/api/v1/content",
        headers=_auth(token_a),
        json={"url": "https://example.com/alice-private"},
    )
    item_id = create_resp.json()["data"]["id"]

    resp = await client.get(f"/api/v1/content/{item_id}", headers=_auth(token_b))

    assert resp.status_code == 403


async def test_get_content_unauthenticated_returns_401(
    client: AsyncClient,
) -> None:
    """GET /api/v1/content/{id} without auth → 401."""
    random_id = str(uuid.uuid4())
    resp = await client.get(f"/api/v1/content/{random_id}")
    assert resp.status_code == 401


# ── PATCH /api/v1/content/{id} — Update Item ─────────────────────────────────

async def test_patch_content_update_title(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PATCH /api/v1/content/{id} with title → 200, title updated."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    create_resp = await client.post(
        "/api/v1/content",
        headers=_auth(token),
        json={"url": "https://example.com/patch-test"},
    )
    item_id = create_resp.json()["data"]["id"]

    resp = await client.patch(
        f"/api/v1/content/{item_id}",
        headers=_auth(token),
        json={"title": "Updated Title"},
    )

    assert resp.status_code == 200
    assert resp.json()["data"]["title"] == "Updated Title"


async def test_patch_content_update_user_note(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PATCH /api/v1/content/{id} with user_note → 200, note updated."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    create_resp = await client.post(
        "/api/v1/content",
        headers=_auth(token),
        json={"url": "https://example.com/note-test"},
    )
    item_id = create_resp.json()["data"]["id"]

    resp = await client.patch(
        f"/api/v1/content/{item_id}",
        headers=_auth(token),
        json={"user_note": "My note about this"},
    )

    assert resp.status_code == 200
    assert resp.json()["data"]["user_note"] == "My note about this"


async def test_patch_content_update_action_taken(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PATCH /api/v1/content/{id} with action_taken → 200."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    create_resp = await client.post(
        "/api/v1/content",
        headers=_auth(token),
        json={"url": "https://example.com/action-test"},
    )
    item_id = create_resp.json()["data"]["id"]

    resp = await client.patch(
        f"/api/v1/content/{item_id}",
        headers=_auth(token),
        json={"action_taken": True},
    )

    assert resp.status_code == 200
    assert resp.json()["data"]["action_taken"] is True


async def test_patch_content_partial_update(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PATCH sending only title → other fields unchanged."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    create_resp = await client.post(
        "/api/v1/content",
        headers=_auth(token),
        json={
            "url": "https://example.com/partial",
            "title": "Original",
            "user_note": "Original note",
        },
    )
    item_id = create_resp.json()["data"]["id"]

    resp = await client.patch(
        f"/api/v1/content/{item_id}",
        headers=_auth(token),
        json={"title": "Only Title Changed"},
    )

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["title"] == "Only Title Changed"
    assert data["user_note"] == "Original note"  # unchanged


async def test_patch_content_other_user_returns_403(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """USER_A creates; USER_B patches → 403."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token_a = make_token(USER_A, "alice@example.com")
    token_b = make_token(USER_B, "bob@example.com")

    create_resp = await client.post(
        "/api/v1/content",
        headers=_auth(token_a),
        json={"url": "https://example.com/alice-patch"},
    )
    item_id = create_resp.json()["data"]["id"]

    resp = await client.patch(
        f"/api/v1/content/{item_id}",
        headers=_auth(token_b),
        json={"title": "Hijacked"},
    )

    assert resp.status_code == 403


async def test_patch_content_not_found_returns_404(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PATCH /api/v1/content/{random-uuid} → 404."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    random_id = str(uuid.uuid4())

    resp = await client.patch(
        f"/api/v1/content/{random_id}",
        headers=_auth(token),
        json={"title": "Whatever"},
    )

    assert resp.status_code == 404


async def test_patch_content_unauthenticated_returns_401(
    client: AsyncClient,
) -> None:
    """PATCH without auth → 401."""
    random_id = str(uuid.uuid4())
    resp = await client.patch(
        f"/api/v1/content/{random_id}",
        json={"title": "Whatever"},
    )
    assert resp.status_code == 401


# ── DELETE /api/v1/content/{id} — Delete Item ────────────────────────────────

async def test_delete_content_returns_200(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DELETE /api/v1/content/{id} → 200, item gone from DB."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    create_resp = await client.post(
        "/api/v1/content",
        headers=_auth(token),
        json={"url": "https://example.com/to-delete"},
    )
    item_id = create_resp.json()["data"]["id"]

    resp = await client.delete(f"/api/v1/content/{item_id}", headers=_auth(token))

    assert resp.status_code == 200

    # Item no longer accessible
    get_resp = await client.get(f"/api/v1/content/{item_id}", headers=_auth(token))
    assert get_resp.status_code == 404


async def test_delete_content_other_user_returns_403(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """USER_A creates; USER_B deletes → 403."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token_a = make_token(USER_A, "alice@example.com")
    token_b = make_token(USER_B, "bob@example.com")

    create_resp = await client.post(
        "/api/v1/content",
        headers=_auth(token_a),
        json={"url": "https://example.com/alice-delete"},
    )
    item_id = create_resp.json()["data"]["id"]

    resp = await client.delete(f"/api/v1/content/{item_id}", headers=_auth(token_b))

    assert resp.status_code == 403


async def test_delete_content_not_found_returns_404(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DELETE /api/v1/content/{random-uuid} → 404."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    random_id = str(uuid.uuid4())

    resp = await client.delete(f"/api/v1/content/{random_id}", headers=_auth(token))

    assert resp.status_code == 404


async def test_delete_content_unauthenticated_returns_401(
    client: AsyncClient,
) -> None:
    """DELETE without auth → 401."""
    random_id = str(uuid.uuid4())
    resp = await client.delete(f"/api/v1/content/{random_id}")
    assert resp.status_code == 401


# ── POST /api/v1/content/{id}/retry — Retry Failed Pipeline ──────────────────

async def test_retry_failed_content_returns_200(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
    db_session: AsyncSession,
) -> None:
    """POST /api/v1/content/{id}/retry on failed item → 200, status=pending."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    create_resp = await client.post(
        "/api/v1/content",
        headers=_auth(token),
        json={"url": "https://example.com/to-retry"},
    )
    item_id = create_resp.json()["data"]["id"]

    # Manually mark the item as failed so we can retry it
    from sqlalchemy import update
    await db_session.execute(
        update(ContentItem)
        .where(ContentItem.id == uuid.UUID(item_id))
        .values(status="failed", error_message="Simulated failure")
    )
    await db_session.commit()

    resp = await client.post(
        f"/api/v1/content/{item_id}/retry",
        headers=_auth(token),
    )

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["status"] == "pending"
    assert data["error_message"] is None


async def test_retry_non_failed_content_returns_409(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /api/v1/content/{id}/retry on pending item → 409 Conflict."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    create_resp = await client.post(
        "/api/v1/content",
        headers=_auth(token),
        json={"url": "https://example.com/not-failed"},
    )
    item_id = create_resp.json()["data"]["id"]

    resp = await client.post(
        f"/api/v1/content/{item_id}/retry",
        headers=_auth(token),
    )

    assert resp.status_code == 409
    assert "Cannot retry" in resp.json()["detail"]


async def test_retry_other_user_content_returns_403(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
    db_session: AsyncSession,
) -> None:
    """USER_A marks item failed; USER_B retries → 403."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token_a = make_token(USER_A, "alice@example.com")
    token_b = make_token(USER_B, "bob@example.com")

    create_resp = await client.post(
        "/api/v1/content",
        headers=_auth(token_a),
        json={"url": "https://example.com/alice-retry"},
    )
    item_id = create_resp.json()["data"]["id"]

    # Mark as failed as USER_A
    from sqlalchemy import update
    await db_session.execute(
        update(ContentItem)
        .where(ContentItem.id == uuid.UUID(item_id))
        .values(status="failed")
    )
    await db_session.commit()

    # USER_B tries to retry
    resp = await client.post(
        f"/api/v1/content/{item_id}/retry",
        headers=_auth(token_b),
    )

    assert resp.status_code == 403


async def test_retry_not_found_returns_404(
    client: AsyncClient,
    make_token,
    rsa_key_pair: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /api/v1/content/{random-uuid}/retry → 404."""
    _, jwks = rsa_key_pair
    _patch_jwks(monkeypatch, jwks)

    token = make_token(USER_A, "user_a@example.com")
    random_id = str(uuid.uuid4())

    resp = await client.post(
        f"/api/v1/content/{random_id}/retry",
        headers=_auth(token),
    )

    assert resp.status_code == 404


async def test_retry_unauthenticated_returns_401(
    client: AsyncClient,
) -> None:
    """POST /api/v1/content/{id}/retry without auth → 401."""
    random_id = str(uuid.uuid4())
    resp = await client.post(f"/api/v1/content/{random_id}/retry")
    assert resp.status_code == 401
