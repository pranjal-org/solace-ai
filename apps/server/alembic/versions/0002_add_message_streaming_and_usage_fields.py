"""Add streaming, thinking, model, and usage fields to messages.

Revision ID: 0002_message_streaming_usage
Revises: 0001_initial
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_message_streaming_usage"
down_revision: str | Sequence[str] | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("thinking", sa.Text(), nullable=True))
    op.add_column(
        "messages",
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default="complete",
        ),
    )
    op.add_column(
        "messages",
        sa.Column("model", sa.String(length=100), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column("input_tokens", sa.Integer(), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column("output_tokens", sa.Integer(), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column("thinking_tokens", sa.Integer(), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column("estimated_cost_usd", sa.Float(), nullable=True),
    )
    op.create_check_constraint(
        "ck_messages_status",
        "messages",
        "status IN ('streaming', 'complete', 'cancelled', 'error')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_messages_status", "messages", type_="check")
    op.drop_column("messages", "estimated_cost_usd")
    op.drop_column("messages", "thinking_tokens")
    op.drop_column("messages", "output_tokens")
    op.drop_column("messages", "input_tokens")
    op.drop_column("messages", "model")
    op.drop_column("messages", "status")
    op.drop_column("messages", "thinking")
