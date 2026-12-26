import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from solace.db.models import (
    MCP_SERVER_NAME_MAX_LENGTH,
    MCP_TOOL_NAME_MAX_LENGTH,
    McpTransport,
    ToolCallStatus,
)

McpConnectionStatus = Literal["disconnected", "connecting", "connected", "error"]
ToolApprovalDecision = Literal["allow_once", "always", "deny"]


class McpServerCreateRequest(BaseModel):
    """Request payload for registering a new MCP server configuration."""

    name: str = Field(..., min_length=1, max_length=MCP_SERVER_NAME_MAX_LENGTH)
    transport: McpTransport = "stdio"
    command: str = Field(..., min_length=1, max_length=255)
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    enabled: bool = True

    @field_validator("name", "command", mode="before")
    @classmethod
    def strip_required_text(cls, value: object) -> object:
        """Trim surrounding whitespace before enforcing non-empty validation."""
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("args", mode="before")
    @classmethod
    def validate_args(cls, value: object) -> object:
        """Ensure command arguments are non-empty strings."""
        if value is None:
            return []
        if not isinstance(value, list):
            return value
        return [str(item) for item in value]

    @field_validator("env", mode="before")
    @classmethod
    def validate_env(cls, value: object) -> object:
        """Normalize env keys/values and drop blank keys."""
        if value is None:
            return {}
        if not isinstance(value, dict):
            return value
        cleaned: dict[str, str] = {}
        for key, val in value.items():
            key_str = str(key).strip()
            if not key_str:
                continue
            cleaned[key_str] = str(val)
        return cleaned


class McpServerUpdateRequest(BaseModel):
    """Request payload for updating an existing MCP server configuration."""

    name: str | None = Field(
        default=None, min_length=1, max_length=MCP_SERVER_NAME_MAX_LENGTH
    )
    command: str | None = Field(default=None, min_length=1, max_length=255)
    args: list[str] | None = None
    env: dict[str, str] | None = None
    enabled: bool | None = None

    @field_validator("name", "command", mode="before")
    @classmethod
    def strip_optional_text(cls, value: object) -> object:
        """Trim surrounding whitespace when a string field is supplied."""
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("env", mode="before")
    @classmethod
    def validate_optional_env(cls, value: object) -> object:
        """Normalize env entries when supplied (None preserves existing env)."""
        if value is None or not isinstance(value, dict):
            return value
        cleaned: dict[str, str] = {}
        for key, val in value.items():
            key_str = str(key).strip()
            if not key_str:
                continue
            cleaned[key_str] = str(val)
        return cleaned


class McpServerResponse(BaseModel):
    """Serialized MCP server configuration with masked secret env values."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    transport: McpTransport
    command: str
    args: list[str]
    env_keys: list[str]
    enabled: bool
    status: McpConnectionStatus = "disconnected"
    tool_count: int = 0
    error_detail: str | None = None
    created_at: datetime
    updated_at: datetime


class McpToolInfo(BaseModel):
    """Metadata and JSON input schema for a tool discovered on an MCP server."""

    mcp_server_id: uuid.UUID
    server_name: str
    name: str
    qualified_name: str
    description: str = ""
    input_schema: dict[str, Any] = Field(default_factory=dict)


class ToolApprovalRuleResponse(BaseModel):
    """Serialized 'Always allow' rule for a ``(mcp_server_id, tool_name)`` pair."""

    id: uuid.UUID
    mcp_server_id: uuid.UUID
    server_name: str
    tool_name: str = Field(..., max_length=MCP_TOOL_NAME_MAX_LENGTH)
    created_at: datetime


class ToolCallResponse(BaseModel):
    """Serialized audit record for a tool invocation attached to a message."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    message_id: uuid.UUID
    mcp_server_id: uuid.UUID | None
    server_name: str
    tool_name: str
    arguments: dict[str, Any]
    status: ToolCallStatus
    result: str | None = None
    error_detail: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class ToolApprovalDecisionRequest(BaseModel):
    """User decision submitted for a pending tool approval prompt."""

    decision: ToolApprovalDecision
