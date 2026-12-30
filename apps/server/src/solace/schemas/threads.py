import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from solace.db.models import TITLE_MAX_LENGTH, MessageStatus
from solace.schemas.mcp import ToolCallResponse

MAX_MESSAGE_CONTENT_LENGTH = 5000
ChatMode = Literal["chat", "deep_research"]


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
    blocks: list[dict[str, Any]] = Field(default_factory=list)
    status: MessageStatus = "complete"
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    thinking_tokens: int | None = None
    estimated_cost_usd: float | None = None
    tool_calls: list[ToolCallResponse] = Field(default_factory=list)
    created_at: datetime


class MessageCreateRequest(BaseModel):
    """Request payload for sending a user message in a thread."""

    content: str = Field(..., min_length=1, max_length=MAX_MESSAGE_CONTENT_LENGTH)
    mode: ChatMode = "chat"

    @field_validator("content", mode="before")
    @classmethod
    def strip_content(cls, value: object) -> object:
        """Trim surrounding whitespace before enforcing non-empty validation."""
        if isinstance(value, str):
            return value.strip()
        return value


class MessageListResponse(BaseModel):
    """Paginated collection of messages within a thread."""

    items: list[MessageResponse]
    total: int
    limit: int
    offset: int


class ThreadUsageResponse(BaseModel):
    """Aggregated token usage and estimated cost totals for a thread."""

    thread_id: uuid.UUID
    input_tokens: int
    output_tokens: int
    thinking_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    unpriced_messages: int


class RunCancelResponse(BaseModel):
    """Response body returned when cancelling an active streaming run."""

    run_id: uuid.UUID
    status: Literal["cancelling"]
