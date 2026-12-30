"""Replace messages.content and messages.thinking with messages.blocks JSON.

Revision ID: 0006_replace_content_with_blocks
Revises: 0005_add_mcp_oauth
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_replace_content_with_blocks"
down_revision: str | Sequence[str] | None = "0005_add_mcp_oauth"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("TRUNCATE TABLE tool_calls, messages")
    op.drop_column("messages", "thinking")
    op.drop_column("messages", "content")
    op.add_column(
        "messages",
        sa.Column(
            "blocks",
            sa.JSON(),
            nullable=False,
            server_default="[]",
        ),
    )


def downgrade() -> None:
    op.execute("TRUNCATE TABLE tool_calls, messages")
    op.drop_column("messages", "blocks")
    op.add_column(
        "messages",
        sa.Column(
            "content",
            sa.Text(),
            nullable=False,
            server_default="",
        ),
    )
    op.add_column(
        "messages",
        sa.Column("thinking", sa.Text(), nullable=True),
    )
