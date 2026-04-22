"""HMAC-SHA256 webhook signature verification (Supabase-compatible)."""

import hashlib
import hmac
import time

from fastapi import HTTPException, Request, status

CLOCK_TOLERANCE_SECONDS = 300  # 5 minutes


async def verify_webhook_signature(request: Request, secret: str) -> bytes:
    """Verify Supabase webhook HMAC-SHA256 signature.

    Expected headers:
      webhook-id: unique message ID
      webhook-timestamp: Unix timestamp (seconds)
      webhook-signature: "v1,<hex>"

    Returns raw body bytes on success. Raises 401 on failure.
    """
    webhook_id = request.headers.get("webhook-id", "")
    timestamp = request.headers.get("webhook-timestamp", "")
    signature_header = request.headers.get("webhook-signature", "")

    if not all([webhook_id, timestamp, signature_header]):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail={"error": "missing_webhook_headers"},
        )

    # Reject stale webhooks (replay attack prevention)
    try:
        ts = int(timestamp)
        if abs(time.time() - ts) > CLOCK_TOLERANCE_SECONDS:
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                detail={"error": "webhook_timestamp_expired"},
            )
    except ValueError:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail={"error": "invalid_timestamp"},
        )

    body = await request.body()

    # Compute expected signature: "{webhook_id}.{timestamp}.{body}"
    signed_content = f"{webhook_id}.{timestamp}.{body.decode()}"
    expected = hmac.new(
        secret.encode(),
        signed_content.encode(),
        hashlib.sha256,
    ).hexdigest()

    # Parse signature header (format: "v1,<hex>" or "v1,<hex> v1,<hex>")
    provided = [s.strip()[3:] for s in signature_header.split() if s.startswith("v1,")]
    if not provided:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail={"error": "invalid_signature_format"},
        )

    # Constant-time comparison
    if not any(hmac.compare_digest(expected, p) for p in provided):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail={"error": "invalid_signature"},
        )

    return body
