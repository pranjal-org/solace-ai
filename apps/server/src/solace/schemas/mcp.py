import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from solace.db.models import (
    MCP_SERVER_NAME_MAX_LENGTH,
    MCP_SERVER_URL_MAX_LENGTH,
    MCP_TOOL_NAME_MAX_LENGTH,
    McpAuthType,
    McpTransport,
    ToolCallStatus,
)

McpConnectionStatus = Literal["disconnected", "connecting", "connected", "error"]
McpOAuthStatus = Literal["none", "pending", "authorized", "expired"]
ToolApprovalDecision = Literal["allow_once", "always", "deny"]


def _normalize_string_dict(value: object) -> object:
    """Normalize dict keys/values to strings and drop blank keys."""
    if value is None or not isinstance(value, dict):
        return value
    cleaned: dict[str, str] = {}
    for key, val in value.items():
        key_str = str(key).strip()
        if not key_str:
            continue
        cleaned[key_str] = str(val)
    return cleaned


class McpServerCreateRequest(BaseModel):
    """Request payload for registering a ``stdio`` or ``streamable_http`` MCP server."""

    name: str = Field(..., min_length=1, max_length=MCP_SERVER_NAME_MAX_LENGTH)
    transport: McpTransport = "stdio"
    command: str | None = Field(default=None, max_length=255)
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    url: str | None = Field(default=None, max_length=MCP_SERVER_URL_MAX_LENGTH)
    headers: dict[str, str] = Field(default_factory=dict)
    auth_type: McpAuthType = "none"
    oauth_scope: str | None = Field(default=None, max_length=512)
    oauth_client_id: str | None = Field(default=None, max_length=255)
    oauth_client_secret: str | None = Field(default=None, max_length=512)
    enabled: bool = True

    @field_validator(
        "name",
        "command",
        "url",
        "oauth_scope",
        "oauth_client_id",
        "oauth_client_secret",
        mode="before",
    )
    @classmethod
    def strip_text_fields(cls, value: object) -> object:
        """Trim surrounding whitespace; empty optional command/url become ``None``."""
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator("args", mode="before")
    @classmethod
    def validate_args(cls, value: object) -> object:
        """Ensure command arguments are strings."""
        if value is None:
            return []
        if not isinstance(value, list):
            return value
        return [str(item) for item in value]

    @field_validator("env", "headers", mode="before")
    @classmethod
    def validate_kv_dicts(cls, value: object) -> object:
        """Normalize env/header dictionaries and drop blank keys."""
        if value is None:
            return {}
        return _normalize_string_dict(value)

    @model_validator(mode="after")
    def validate_transport_fields(self) -> "McpServerCreateRequest":
        """Enforce transport-specific required fields."""
        if self.transport == "stdio":
            if not self.command:
                raise ValueError("command is required for stdio MCP servers")
            if self.url is not None:
                raise ValueError("url is not allowed for stdio MCP servers")
            if self.auth_type != "none":
                raise ValueError("OAuth is only supported for streamable_http MCP servers")
        elif self.transport == "streamable_http":
            if not self.url:
                raise ValueError("url is required for streamable_http MCP servers")
            if self.command is not None:
                raise ValueError("command is not allowed for streamable_http MCP servers")
        return self


class McpServerUpdateRequest(BaseModel):
    """Request payload for updating an existing MCP server (transport is immutable)."""

    name: str | None = Field(
        default=None, min_length=1, max_length=MCP_SERVER_NAME_MAX_LENGTH
    )
    command: str | None = Field(default=None, max_length=255)
    args: list[str] | None = None
    env: dict[str, str] | None = None
    url: str | None = Field(default=None, max_length=MCP_SERVER_URL_MAX_LENGTH)
    headers: dict[str, str] | None = None
    auth_type: McpAuthType | None = None
    oauth_scope: str | None = Field(default=None, max_length=512)
    oauth_client_id: str | None = Field(default=None, max_length=255)
    oauth_client_secret: str | None = Field(default=None, max_length=512)
    enabled: bool | None = None

    @field_validator(
        "name",
        "command",
        "url",
        "oauth_scope",
        "oauth_client_id",
        "oauth_client_secret",
        mode="before",
    )
    @classmethod
    def strip_optional_text(cls, value: object) -> object:
        """Trim surrounding whitespace when a string field is supplied."""
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator("env", "headers", mode="before")
    @classmethod
    def validate_optional_kv_dicts(cls, value: object) -> object:
        """Normalize env/header entries when supplied (None preserves existing values)."""
        return _normalize_string_dict(value)


class McpServerResponse(BaseModel):
    """Serialized MCP server configuration with masked secret env and header values."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    transport: McpTransport
    command: str | None = None
    args: list[str]
    env_keys: list[str]
    url: str | None = None
    header_keys: list[str]
    auth_type: McpAuthType = "none"
    oauth_scope: str | None = None
    oauth_client_id: str | None = None
    oauth_has_client_secret: bool = False
    oauth_status: McpOAuthStatus = "none"
    enabled: bool
    status: McpConnectionStatus = "disconnected"
    tool_count: int = 0
    error_detail: str | None = None
    created_at: datetime
    updated_at: datetime


class McpOAuthStartResponse(BaseModel):
    """Payload returned to open the provider's OAuth consent popup."""

    authorization_url: str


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
