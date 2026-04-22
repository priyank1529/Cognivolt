from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse


class NotFoundError(Exception):
    """Raised when a requested resource does not exist in the database.

    Mapped to HTTP 404 by register_exception_handlers.
    Accepts an optional resource_id for a more descriptive error message.
    """

    def __init__(self, resource: str, resource_id: str | None = None) -> None:
        self.resource = resource
        self.resource_id = resource_id
        detail = f"{resource} not found"
        if resource_id:
            detail = f"{resource} '{resource_id}' not found"
        super().__init__(detail)


class ForbiddenError(Exception):
    """Raised when the authenticated user does not own the requested resource.

    Mapped to HTTP 403. Returning 403 (rather than 404) signals that the
    resource exists but is inaccessible to this user — useful for UX clarity
    when a user may have a stale link or a typo in a shared ID.
    """

    def __init__(self, message: str = "Access denied") -> None:
        super().__init__(message)


class UnauthorizedError(Exception):
    """Raised when a request arrives with no valid authentication credentials.

    Mapped to HTTP 401. Distinct from ForbiddenError — 401 means "prove who
    you are first"; 403 means "we know who you are, but you can't do this".
    """

    def __init__(self, message: str = "Authentication required") -> None:
        super().__init__(message)


class AppValidationError(Exception):
    """Raised for application-level validation failures not caught by Pydantic.

    Named AppValidationError (not ValidationError) to avoid shadowing
    pydantic.ValidationError, which FastAPI registers its own handler for.
    Mapped to HTTP 422.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message)


class ConflictError(Exception):
    """Raised when an operation would violate a uniqueness constraint.

    Examples: registering an email that already exists, creating a duplicate tag.
    Mapped to HTTP 409.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message)


def _error_body(error: str, detail: str | None, code: str | None) -> dict:  # type: ignore[type-arg]
    """Build the standard error response envelope used across all error handlers.

    Returns a dict matching the API contract:
        {"error": "...", "detail": "...", "code": "ERROR_CODE"}
    """
    return {"error": error, "detail": detail, "code": code}


def register_exception_handlers(app: FastAPI) -> None:
    """Register all custom exception handlers on the FastAPI application.

    Each handler converts a domain exception into a JSON response with the
    correct HTTP status code and the standard error envelope format.
    Call this once during application startup (see app/main.py).
    """

    @app.exception_handler(NotFoundError)
    async def not_found_handler(request: Request, exc: NotFoundError) -> JSONResponse:
        """Convert NotFoundError → 404 JSON response."""
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=_error_body(str(exc), None, "NOT_FOUND"),
        )

    @app.exception_handler(ForbiddenError)
    async def forbidden_handler(request: Request, exc: ForbiddenError) -> JSONResponse:
        """Convert ForbiddenError → 403 JSON response."""
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content=_error_body(str(exc), None, "FORBIDDEN"),
        )

    @app.exception_handler(UnauthorizedError)
    async def unauthorized_handler(
        request: Request, exc: UnauthorizedError
    ) -> JSONResponse:
        """Convert UnauthorizedError → 401 JSON response."""
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content=_error_body(str(exc), None, "UNAUTHORIZED"),
        )

    @app.exception_handler(AppValidationError)
    async def validation_handler(request: Request, exc: AppValidationError) -> JSONResponse:
        """Convert AppValidationError → 422 JSON response."""
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=_error_body(str(exc), None, "VALIDATION_ERROR"),
        )

    @app.exception_handler(ConflictError)
    async def conflict_handler(request: Request, exc: ConflictError) -> JSONResponse:
        """Convert ConflictError → 409 JSON response."""
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=_error_body(str(exc), None, "CONFLICT"),
        )
