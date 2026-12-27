"""Add url and headers columns to mcp_servers for streamable_http transport.

Revision ID: 0004_http_mcp_fields
Revises: 0003_mcp_and_tool_tables
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_http_mcp_fields"
down_revision: str | Sequence[str] | None = "0003_mcp_and_tool_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "mcp_servers",
        "command",
        existing_type=sa.String(length=255),
        nullable=True,
    )
    op.add_column(
        "mcp_servers",
        sa.Column("url", sa.String(length=2048), nullable=True),
    )
    op.add_column(
        "mcp_servers",
        sa.Column("headers", sa.JSON(), nullable=False, server_default="{}"),
    )
    op.drop_constraint("ck_mcp_servers_transport", "mcp_servers", type_="check")
    op.create_check_constraint(
        "ck_mcp_servers_transport",
        "mcp_servers",
        "transport IN ('stdio', 'streamable_http')",
    )
    op.create_check_constraint(
        "ck_mcp_servers_transport_fields",
        "mcp_servers",
        "(transport = 'stdio' AND command IS NOT NULL AND url IS NULL) OR "
        "(transport = 'streamable_http' AND url IS NOT NULL AND command IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_mcp_servers_transport_fields", "mcp_servers", type_="check"
    )
    op.drop_constraint("ck_mcp_servers_transport", "mcp_servers", type_="check")
    op.create_check_constraint(
        "ck_mcp_servers_transport",
        "mcp_servers",
        "transport IN ('stdio')",
    )
    op.drop_column("mcp_servers", "headers")
    op.drop_column("mcp_servers", "url")
    op.alter_column(
        "mcp_servers",
        "command",
        existing_type=sa.String(length=255),
        nullable=False,
    )
