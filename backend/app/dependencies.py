import uuid
from collections.abc import AsyncGenerator
from typing import Annotated

import structlog
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import bearer_scheme, verify_supabase_token
from app.database import async_session_factory
from app.models.user import User

_auth_logger = structlog.get_logger("auth")


class CurrentUserModel(BaseModel):
    """JWT-claims model populated from the decoded Supabase JWT payload.

    This is distinct from the SQLAlchemy ``User`` ORM model — it carries the
    raw claims present in the token and is not backed by a database row.
    """

    user_id: str
    email: str | None
    role: str
    app_metadata: dict
    user_metadata: dict
    expires_at: int | None = None


async def get_db() -> AsyncGenerator[AsyncSession]:
    """Yield an async DB session; commit on success, rollback on exception."""
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def _get_or_create_user(
    db: AsyncSession,
    user_id: str,
    email: str | None,
) -> User:
    """Fetch the user from DB or create on first authenticated request.

    Called on every authenticated request — kept lean (one SELECT, one INSERT
    only on first login). The user_id string is cast to uuid.UUID to match the
    PostgreSQL UUID column type.
    """
    uid = uuid.UUID(user_id)
    result = await db.execute(select(User).where(User.id == uid))
    user = result.scalar_one_or_none()

    if user is None:
        user = User(id=uid, email=email or "")
        db.add(user)
        await db.commit()
        await db.refresh(user)

    return user


async def get_jwt_payload(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
) -> dict:
    """FastAPI dependency: validate Supabase JWT and return the raw payload.

    Does NOT hit the database. Useful for endpoints that only need JWT claims
    (e.g. /auth/verify, /users/me/providers).
    """
    payload = await verify_supabase_token(credentials.credentials)
    user_id: str | None = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing subject claim",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """FastAPI dependency: validate Supabase JWT and return the active user.

    Flow:
      1. verify_supabase_token validates the RS256 JWT via cached JWKS.
      2. Extract sub (user UUID) and email from the decoded payload.
      3. Fetch or create the user record in our database.
      4. Reject soft-deleted accounts with 403.
      5. Reject suspended accounts with 403.

    Raises HTTPException:
      - 401 for expired or invalid tokens (from verify_supabase_token)
      - 403 for missing Authorization header (HTTPBearer auto_error=True)
      - 403 for soft-deleted or suspended accounts
    """
    try:
        payload = await verify_supabase_token(credentials.credentials)
    except HTTPException as exc:
        request_id = request.headers.get("x-request-id", "unknown")
        error_code = exc.detail if isinstance(exc.detail, str) else "auth_error"
        path = str(request.url.path)
        _auth_logger.warning(
            "auth_failure",
            error_code=error_code,
            request_id=request_id,
            path=path,
        )
        raise

    user_id: str | None = payload.get("sub")
    email: str | None = payload.get("email")

    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing subject claim",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = await _get_or_create_user(db, user_id=user_id, email=email)

    if user.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account has been deleted",
        )

    # Suspended check — field may not exist yet (added in Phase 2)
    if getattr(user, "suspended", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": "account_suspended"},
        )

    return user


# ── Optional auth dependency ─────────────────────────────────────────────────

_optional_bearer = HTTPBearer(auto_error=False)


async def get_optional_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_optional_bearer),
    db: AsyncSession = Depends(get_db),
) -> User | None:
    """Returns current user or None if no token provided.

    Uses HTTPBearer(auto_error=False) so missing Authorization header
    returns None instead of 403.
    """
    if credentials is None:
        return None
    return await get_current_user(request=request, credentials=credentials, db=db)


# ── Role-based access control ────────────────────────────────────────────────


def require_role(role: str):
    """Dependency factory: raises 403 if JWT role doesn't match.

    Usage:
        @router.get("/admin", dependencies=[Depends(require_role("service_role"))])
        async def admin_endpoint(): ...
    """
    async def _require_role(
        credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    ) -> dict:
        payload = await verify_supabase_token(credentials.credentials)
        jwt_role = payload.get("role", "")
        if jwt_role != role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"error": "insufficient_role", "required": role, "got": jwt_role},
            )
        return payload
    return _require_role


# ── Type aliases for route injection ─────────────────────────────────────────
async def get_current_user_strict(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Like get_current_user but returns 404 if user profile does not exist.

    Does NOT auto-create the user. Used by GET/PATCH/DELETE /users/me where
    the caller must have already created their profile via POST /users/me.
    """
    payload = await verify_supabase_token(credentials.credentials)

    user_id: str | None = payload.get("sub")

    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing subject claim",
            headers={"WWW-Authenticate": "Bearer"},
        )

    uid = uuid.UUID(user_id)
    result = await db.execute(select(User).where(User.id == uid))
    user = result.scalar_one_or_none()

    if user is None or user.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "user_not_found"},
        )

    if getattr(user, "suspended", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": "account_suspended"},
        )

    return user


DbSession = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]
StrictUser = Annotated[User, Depends(get_current_user_strict)]
JwtPayload = Annotated[dict, Depends(get_jwt_payload)]
OptionalUser = Annotated[User | None, Depends(get_optional_user)]
