"""Add OAuth 2.1 fields to mcp_servers for remote HTTP authentication.

Revision ID: 0005_add_mcp_oauth
Revises: 0004_http_mcp_fields
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_add_mcp_oauth"
down_revision: str | Sequence[str] | None = "0004_http_mcp_fields"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "mcp_servers",
        sa.Column(
            "auth_type",
            sa.String(length=16),
            nullable=False,
            server_default="none",
        ),
    )
    op.add_column(
        "mcp_servers",
        sa.Column("oauth_scope", sa.String(length=512), nullable=True),
    )
    op.add_column(
        "mcp_servers",
        sa.Column("oauth_client_id", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "mcp_servers",
        sa.Column("oauth_client_secret", sa.String(length=512), nullable=True),
    )
    op.add_column(
        "mcp_servers",
        sa.Column("oauth_tokens", sa.JSON(), nullable=True),
    )
    op.add_column(
        "mcp_servers",
        sa.Column("oauth_client_info", sa.JSON(), nullable=True),
    )
    op.create_check_constraint(
        "ck_mcp_servers_auth_type",
        "mcp_servers",
        "auth_type IN ('none', 'oauth')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_mcp_servers_auth_type", "mcp_servers", type_="check")
    op.drop_column("mcp_servers", "oauth_client_info")
    op.drop_column("mcp_servers", "oauth_tokens")
    op.drop_column("mcp_servers", "oauth_client_secret")
    op.drop_column("mcp_servers", "oauth_client_id")
    op.drop_column("mcp_servers", "oauth_scope")
    op.drop_column("mcp_servers", "auth_type")
