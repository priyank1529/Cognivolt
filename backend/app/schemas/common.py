from typing import Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class StandardResponse(BaseModel, Generic[T]):
    """Single-item response envelope: {"data": {...}, "message": "Success"}"""

    data: T
    message: str = "Success"


class ListResponse(BaseModel, Generic[T]):
    """Paginated list response envelope."""

    data: list[T]
    total: int
    page: int
    page_size: int
    message: str = "Success"


class ErrorResponse(BaseModel):
    """Error response envelope: {"error": "...", "detail": "...", "code": "..."}"""

    error: str
    detail: str | None = None
    code: str | None = None
