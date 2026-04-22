"""Supabase JWT verification via JWKS (RS256).

Flow:
  1. Fetch Supabase's public JWKS endpoint once and cache in memory.
  2. On each request, decode the RS256 JWT locally — no Supabase API call.
  3. If verification fails (possible key rotation), clear cache and retry once.

This module contains pure crypto logic — no FastAPI dependencies.
FastAPI DI wiring lives in app/dependencies.py.
"""

import threading
import time
from typing import Any

import httpx
from cachetools import TTLCache
from fastapi import HTTPException, status
from fastapi.security import HTTPBearer
from jose import JWTError, jwt

from app.config import settings

# HTTPBearer extracts the token from Authorization: Bearer <token>.
# auto_error=True means missing header returns 403 automatically.
bearer_scheme = HTTPBearer(auto_error=True)

# Module-level JWKS cache — TTLCache auto-expires entries after ttl seconds.
# Protected by _cache_lock (threading.Lock, not asyncio.Lock) because
# TTLCache is not thread-safe and we access it from sync code paths.
_jwks_cache: TTLCache[str, list[dict[str, Any]]] = TTLCache(
    maxsize=10, ttl=settings.jwks_cache_ttl_seconds
)
_cache_lock = threading.Lock()

# Backup stale keys for grace period when JWKS endpoint is down.
_stale_keys: list[dict[str, Any]] | None = None
_jwks_last_success: float | None = None


async def _get_jwks() -> list[dict[str, Any]]:
    """Fetch Supabase JWKS and cache the result.

    Uses TTLCache for automatic expiration. On JWKS endpoint failure,
    falls back to stale cached keys if within the grace period.
    """
    global _stale_keys, _jwks_last_success

    with _cache_lock:
        cached = _jwks_cache.get("keys")
        if cached is not None:
            return cached

    # Cache miss or expired — fetch from Supabase
    try:
        url = f"{settings.supabase_url}/auth/v1/.well-known/jwks.json"
        async with httpx.AsyncClient() as client:
            resp = await client.get(url, timeout=5.0)
            resp.raise_for_status()
            keys = resp.json()["keys"]

        with _cache_lock:
            _jwks_cache["keys"] = keys
        _stale_keys = keys
        _jwks_last_success = time.time()
        return keys

    except (httpx.ConnectError, httpx.TimeoutException):
        # Check stale grace period
        if (
            _jwks_last_success is not None
            and (time.time() - _jwks_last_success) < settings.jwks_stale_grace_seconds
            and _stale_keys is not None
        ):
            return _stale_keys

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"error": "auth_unavailable"},
        )


def _pick_key(keys: list[dict[str, Any]], token: str) -> dict[str, Any]:
    """Select the JWK that matches the token's kid header.

    Falls back to the first key in JWKS if the token has no kid or if no
    matching key is found — handles Supabase projects that omit kid.
    """
    try:
        header = jwt.get_unverified_header(token)
        kid = header.get("kid")
    except JWTError:
        kid = None

    if kid:
        matched = next((k for k in keys if k.get("kid") == kid), None)
        if matched:
            return matched

    return keys[0]


async def verify_supabase_token(token: str) -> dict[str, Any]:
    """Verify a Supabase-issued RS256 JWT using the cached JWKS.

    Returns the decoded payload dict on success.

    Raises HTTPException:
      - 401 if token uses non-RS256 algorithm (HS256 confusion attack)
      - 401 if token is expired
      - 401 if token has wrong audience or issuer
      - 401 if token signature is invalid or malformed
      - 503 if JWKS endpoint is unreachable and stale grace expired
    """
    # ── HS256 rejection: prevent algorithm confusion attacks ──
    try:
        header = jwt.get_unverified_header(token)
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid_token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    alg = header.get("alg")
    if alg not in ("RS256", "ES256"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid_token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    for attempt in range(2):
        try:
            keys = await _get_jwks()
            key_data = _pick_key(keys, token)

            audience: str | None = settings.jwt_audience

            payload = jwt.decode(
                token,
                key_data,
                algorithms=["RS256", "ES256"],
                audience=audience,
                options={"verify_aud": True},
            )

            # ── Issuer validation ──
            # Only validate if supabase_url is configured (non-empty)
            if settings.supabase_url:
                token_iss = payload.get("iss", "")
                if token_iss and not token_iss.startswith(settings.supabase_url):
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Invalid issuer",
                        headers={"WWW-Authenticate": "Bearer"},
                    )

            return payload  # type: ignore[no-any-return]

        except HTTPException:
            # Re-raise our own HTTP exceptions (503 from _get_jwks, issuer check)
            raise

        except (httpx.ConnectError, httpx.TimeoutException):
            # JWKS unreachable — raised if _get_jwks is mocked or bypassed
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={"error": "auth_unavailable"},
            )

        except jwt.ExpiredSignatureError:
            # Expiry is definitive — no point retrying with refreshed keys
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token has expired",
                headers={"WWW-Authenticate": "Bearer"},
            )

        except jwt.JWTClaimsError:
            # Audience mismatch or other claims error
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid audience",
                headers={"WWW-Authenticate": "Bearer"},
            )

        except JWTError:
            if attempt == 0:
                # Signature failure may mean Supabase rotated keys — invalidate and retry
                with _cache_lock:
                    _jwks_cache.pop("keys", None)
                continue
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication token",
                headers={"WWW-Authenticate": "Bearer"},
            )

    # Unreachable — loop always raises on attempt 1, but satisfies type checker
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid authentication token",
    )
