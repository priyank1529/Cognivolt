# Supabase Auth Backend Implementation Guide

This document describes the implementation of P1-T4: Supabase Auth Backend Integration.

## Overview

The authentication system uses Supabase's JWT-based authentication with RS256 signatures. All API requests are authenticated using Bearer tokens from Supabase.

## Architecture

```
Request: GET /api/v1/auth/me  Authorization: Bearer <RS256 JWT>
         |
HTTPBearer -> extracts token
         |
get_current_user() in app/dependencies.py
  +-- verify_supabase_token(token) -> app/core/security.py
  |     +-- Check _jwks_cache (module-level, protected by asyncio.Lock)
  |     +-- If None -> httpx GET {supabase_url}/auth/v1/.well-known/jwks.json
  |     +-- jwt.decode(token, {"keys": jwks}, algorithms=["RS256"], options={"verify_aud": False})
  |     +-- On JWTError: clear cache + retry once (handles Supabase key rotation)
  +-- Extract sub (user UUID) + email from decoded payload
  +-- _get_or_create_user(db, user_id, email)
  +-- Check user.deleted_at -> 403 if soft-deleted
         |
auth.py -> UserResponse.model_validate(current_user) -> 200 JSON
```

## Key Files

| File | Purpose |
|------|---------|
| `app/core/security.py` | JWKS cache + JWT verification with retry logic |
| `app/dependencies.py` | FastAPI DI: `get_current_user`, `_get_or_create_user`, `CurrentUser` |
| `app/api/v1/auth.py` | `GET /api/v1/auth/me` endpoint |
| `app/schemas/user.py` | `UserResponse` (excludes `deleted_at`) |
| `app/models/user.py` | User model with `onboarding_completed` |
| `tests/test_api/test_auth.py` | 9 edge case tests |

## Security Features

### 1. JWKS Caching
- Fetches Supabase's public keys once and caches in memory
- Thread-safe via `asyncio.Lock`
- Single retry on failure (handles Supabase key rotation)

### 2. Soft Delete Protection
- Users with `deleted_at` set return 403 Forbidden
- Message: "Account has been deleted"

### 3. Token Validation
- RS256 signature verification
- Expired tokens return 401 with "Token has expired"
- Invalid tokens return 401 with "Invalid authentication token"
- Missing `sub` claim returns 401

### 4. Response Security
- `deleted_at` never appears in API responses
- Only public fields: `id`, `email`, `name`, `timezone`, `tier`, `preferred_model`, `onboarding_step`, `onboarding_completed`, `created_at`

## API Endpoint

### GET /api/v1/auth/me

**Authentication:** Required (Bearer token)

**Success Response (200):**
```json
{
  "data": {
    "id": "550e8400-e29b-41d4-a716-446655440000",
    "email": "user@example.com",
    "name": null,
    "timezone": "UTC",
    "tier": "free",
    "preferred_model": null,
    "onboarding_step": 0,
    "onboarding_completed": false,
    "created_at": "2024-01-01T00:00:00Z"
  },
  "message": "Success"
}
```

**Error Responses:**
- 401: Token missing, expired, or invalid
- 403: No token provided or account deleted

## Test Coverage

| Test | Description |
|------|-------------|
| `test_get_me_valid_token` | Valid RS256 token → 200 with user profile |
| `test_get_me_expired_token` | Expired token → 401 |
| `test_get_me_no_token` | No Authorization header → 401 |
| `test_get_me_invalid_token` | Tampered/malformed token → 401 |
| `test_get_me_creates_user_on_first_login` | First authenticated request → user created |
| `test_get_me_no_duplicate_user` | Same token twice → same user (no duplicate) |
| `test_get_me_soft_deleted_user` | Soft-deleted user → 403 |
| `test_get_me_token_missing_sub` | Token without `sub` claim → 401 |
| `test_get_me_jwks_fetch_failure` | Supabase unreachable → 401 |

## Environment Variables

```bash
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_ANON_KEY=your-anon-key
SUPABASE_SERVICE_ROLE_KEY=your-service-role-key
```

## Running Tests

```bash
# Run auth tests
uv run pytest tests/test_api/test_auth.py -v

# Run with coverage
uv run pytest tests/test_api/test_auth.py --cov=app/core/security --cov=app/dependencies --cov=app/api/v1/auth --cov-report=term-missing
```

## Supabase Configuration

1. Enable Email/Password auth in Supabase Dashboard
2. Optionally enable Google OAuth
3. Add redirect URLs for localhost and production
4. Copy keys to `.env`

## Future Enhancements

- Token refresh endpoint
- Logout endpoint (token revocation)
- Rate limiting on auth endpoints
- Multi-factor authentication support
