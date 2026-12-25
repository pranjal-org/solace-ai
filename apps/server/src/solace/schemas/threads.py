import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from solace.db.models import TITLE_MAX_LENGTH


class ThreadCreateRequest(BaseModel):
    """Request payload for creating a new thread."""

    title: str | None = Field(default=None, max_length=TITLE_MAX_LENGTH)

    @field_validator("title", mode="before")
    @classmethod
    def strip_optional_title(cls, value: object) -> object:
        """Trim surrounding whitespace and coerce blank strings to ``None``."""
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value


class ThreadModifyRequest(BaseModel):
    """Request payload for renaming an existing thread."""

    title: str = Field(..., min_length=1, max_length=TITLE_MAX_LENGTH)

    @field_validator("title", mode="before")
    @classmethod
    def strip_required_title(cls, value: object) -> object:
        """Trim surrounding whitespace before enforcing non-empty validation."""
        if isinstance(value, str):
            return value.strip()
        return value


class ThreadResponse(BaseModel):
    """Metadata summary for a single thread."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    title_is_auto: bool
    created_at: datetime
    updated_at: datetime


class ThreadListResponse(BaseModel):
    """Paginated collection of thread summaries."""

    items: list[ThreadResponse]
    total: int
    limit: int
    offset: int


class MessageResponse(BaseModel):
    """Serialized representation of a single chat message."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    thread_id: uuid.UUID
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime


class MessageListResponse(BaseModel):
    """Paginated collection of messages within a thread."""

    items: list[MessageResponse]
    total: int
    limit: int
    offset: int
