"""Add mcp_servers, tool_approval_rules, and tool_calls tables.

Revision ID: 0003_mcp_and_tool_tables
Revises: 0002_message_streaming_usage
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_mcp_and_tool_tables"
down_revision: str | Sequence[str] | None = "0002_message_streaming_usage"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "mcp_servers",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=50), nullable=False, unique=True),
        sa.Column("slug", sa.String(length=40), nullable=False, unique=True),
        sa.Column(
            "transport",
            sa.String(length=24),
            nullable=False,
            server_default="stdio",
        ),
        sa.Column("command", sa.String(length=255), nullable=False),
        sa.Column("args", sa.JSON(), nullable=False),
        sa.Column("env", sa.JSON(), nullable=False),
        sa.Column(
            "enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "transport IN ('stdio')",
            name="ck_mcp_servers_transport",
        ),
    )

    op.create_table(
        "tool_approval_rules",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "mcp_server_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("mcp_servers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("tool_name", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "mcp_server_id",
            "tool_name",
            name="uq_tool_approval_rules_server_tool",
        ),
    )
    op.create_index(
        "ix_tool_approval_rules_mcp_server_id",
        "tool_approval_rules",
        ["mcp_server_id"],
    )

    op.create_table(
        "tool_calls",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "message_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("messages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "mcp_server_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("mcp_servers.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("server_name", sa.String(length=50), nullable=False),
        sa.Column("tool_name", sa.String(length=128), nullable=False),
        sa.Column("arguments", sa.JSON(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=24),
            nullable=False,
            server_default="pending_approval",
        ),
        sa.Column("result", sa.Text(), nullable=True),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending_approval', 'running', 'complete', 'denied', 'error', 'cancelled')",
            name="ck_tool_calls_status",
        ),
    )
    op.create_index("ix_tool_calls_message_id", "tool_calls", ["message_id"])
    op.create_index("ix_tool_calls_mcp_server_id", "tool_calls", ["mcp_server_id"])


def downgrade() -> None:
    op.drop_index("ix_tool_calls_mcp_server_id", table_name="tool_calls")
    op.drop_index("ix_tool_calls_message_id", table_name="tool_calls")
    op.drop_table("tool_calls")

    op.drop_index(
        "ix_tool_approval_rules_mcp_server_id",
        table_name="tool_approval_rules",
    )
    op.drop_table("tool_approval_rules")

    op.drop_table("mcp_servers")