import uuid
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from solace.db.base import Base, utc_now

TITLE_MAX_LENGTH = 50
DEFAULT_THREAD_TITLE = "New chat"
MessageStatus = Literal["streaming", "complete", "cancelled", "error"]
MCP_SERVER_NAME_MAX_LENGTH = 50
MCP_SERVER_SLUG_MAX_LENGTH = 40
MCP_SERVER_URL_MAX_LENGTH = 2048
MCP_TOOL_NAME_MAX_LENGTH = 128
McpTransport = Literal["stdio", "streamable_http"]
McpAuthType = Literal["none", "oauth"]
ToolCallStatus = Literal[
    "pending_approval",
    "running",
    "complete",
    "denied",
    "error",
    "cancelled",
]


class Thread(Base):
    """A conversation thread containing ordered messages."""

    __tablename__ = "threads"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    title: Mapped[str] = mapped_column(
        String(TITLE_MAX_LENGTH),
        nullable=False,
        default=DEFAULT_THREAD_TITLE,
    )
    title_is_auto: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        index=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        index=True,
    )

    messages: Mapped[list["Message"]] = relationship(
        back_populates="thread",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Message.created_at, Message.id",
    )


class Message(Base):
    """A single user or assistant message within a thread."""

    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint(
            "role IN ('user', 'assistant')",
            name="ck_messages_role",
        ),
        CheckConstraint(
            "status IN ('streaming', 'complete', 'cancelled', 'error')",
            name="ck_messages_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    thread_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("threads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    blocks: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        server_default="[]",
    )
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="complete",
        server_default="complete",
    )
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    thinking_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    estimated_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        index=True,
    )

    thread: Mapped[Thread] = relationship(back_populates="messages")


class McpServer(Base):
    """Configured Model Context Protocol (MCP) server definition."""

    __tablename__ = "mcp_servers"
    __table_args__ = (
        CheckConstraint(
            "transport IN ('stdio', 'streamable_http')",
            name="ck_mcp_servers_transport",
        ),
        CheckConstraint(
            "(transport = 'stdio' AND command IS NOT NULL AND url IS NULL) OR "
            "(transport = 'streamable_http' AND url IS NOT NULL AND command IS NULL)",
            name="ck_mcp_servers_transport_fields",
        ),
        CheckConstraint(
            "auth_type IN ('none', 'oauth')",
            name="ck_mcp_servers_auth_type",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    name: Mapped[str] = mapped_column(
        String(MCP_SERVER_NAME_MAX_LENGTH),
        nullable=False,
        unique=True,
    )
    slug: Mapped[str] = mapped_column(
        String(MCP_SERVER_SLUG_MAX_LENGTH),
        nullable=False,
        unique=True,
    )
    transport: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="stdio",
        server_default="stdio",
    )
    command: Mapped[str | None] = mapped_column(String(255), nullable=True)
    args: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
    )
    env: Mapped[dict[str, str]] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )
    url: Mapped[str | None] = mapped_column(
        String(MCP_SERVER_URL_MAX_LENGTH),
        nullable=True,
    )
    headers: Mapped[dict[str, str]] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
        server_default="{}",
    )
    auth_type: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="none",
        server_default="none",
    )
    oauth_scope: Mapped[str | None] = mapped_column(String(512), nullable=True)
    oauth_client_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    oauth_client_secret: Mapped[str | None] = mapped_column(String(512), nullable=True)
    oauth_tokens: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True)
    oauth_client_info: Mapped[dict[str, object] | None] = mapped_column(
        JSON, nullable=True
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )

    approval_rules: Mapped[list["ToolApprovalRule"]] = relationship(
        back_populates="server",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ToolApprovalRule(Base):
    """Persisted 'Always allow' permission rule for a ``(mcp_server, tool)`` pair."""

    __tablename__ = "tool_approval_rules"
    __table_args__ = (
        UniqueConstraint(
            "mcp_server_id",
            "tool_name",
            name="uq_tool_approval_rules_server_tool",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    mcp_server_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("mcp_servers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tool_name: Mapped[str] = mapped_column(
        String(MCP_TOOL_NAME_MAX_LENGTH),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )

    server: Mapped[McpServer] = relationship(back_populates="approval_rules")


class ToolCall(Base):
    """Audit record of an MCP tool call associated with an assistant message."""

    __tablename__ = "tool_calls"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_approval', 'running', 'complete', 'denied', 'error', 'cancelled')",
            name="ck_tool_calls_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    message_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("messages.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    mcp_server_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("mcp_servers.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    server_name: Mapped[str] = mapped_column(
        String(MCP_SERVER_NAME_MAX_LENGTH),
        nullable=False,
    )
    tool_name: Mapped[str] = mapped_column(
        String(MCP_TOOL_NAME_MAX_LENGTH),
        nullable=False,
    )
    arguments: Mapped[dict[str, object]] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending_approval",
        server_default="pending_approval",
    )
    result: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
