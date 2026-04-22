import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserCreate(BaseModel):
    email: EmailStr
    display_name: str | None = None
    timezone: str = "UTC"


class UserUpdate(BaseModel):
    display_name: str | None = None
    timezone: str | None = None
    preferred_model: str | None = None
    avatar_url: str | None = None
    interests: list[str] | None = None
    onboarded: bool | None = None  # one-way guard enforced in repository


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    user_id: uuid.UUID = Field(validation_alias="id")
    email: str
    display_name: str | None = None
    avatar_url: str | None = None
    onboarded: bool
    plan: str
    interests: list[str] = []
    created_at: datetime
    # deleted_at, suspended fields intentionally excluded


class ProvidersResponse(BaseModel):
    providers: list[str]
