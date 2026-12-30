import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from solace.db.models import McpServer, Message, Thread, ToolCall


async def test_alembic_creates_expected_tables(test_engine: AsyncEngine) -> None:
    async with test_engine.connect() as conn:
        table_names = await conn.run_sync(
            lambda sync_conn: set(inspect(sync_conn).get_table_names())
        )
    assert {
        "threads",
        "messages",
        "mcp_servers",
        "tool_approval_rules",
        "tool_calls",
        "alembic_version",
    }.issubset(table_names)


async def test_database_connectivity(db_session: AsyncSession) -> None:
    result = await db_session.execute(text("SELECT 1"))
    assert result.scalar_one() == 1


async def test_delete_thread_cascades_messages(db_session: AsyncSession) -> None:
    thread = Thread(title="Cascade test")
    thread.messages.append(Message(role="user", blocks=[{"type": "text", "text": "Hello"}]))
    thread.messages.append(Message(role="assistant", blocks=[{"type": "text", "text": "Hi there"}]))
    db_session.add(thread)
    await db_session.commit()

    await db_session.delete(thread)
    await db_session.commit()

    remaining = (
        await db_session.execute(
            select(Message).where(Message.thread_id == thread.id)
        )
    ).scalars().all()
    assert remaining == []


async def test_messages_streaming_and_usage_columns_exist(
    test_engine: AsyncEngine,
) -> None:
    async with test_engine.connect() as conn:
        columns = await conn.run_sync(
            lambda sync_conn: {
                col["name"] for col in inspect(sync_conn).get_columns("messages")
            }
        )
    assert {
        "blocks",
        "status",
        "model",
        "input_tokens",
        "output_tokens",
        "thinking_tokens",
        "estimated_cost_usd",
    }.issubset(columns)
    assert "content" not in columns
    assert "thinking" not in columns


async def test_messages_status_check_constraint(db_session: AsyncSession) -> None:
    thread = Thread(title="Status check")
    db_session.add(thread)
    await db_session.flush()

    db_session.add(Message(thread_id=thread.id, role="assistant", status="bogus"))
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


async def test_mcp_and_tool_call_constraints(db_session: AsyncSession) -> None:
    db_session.add(
        McpServer(name="Bad transport", slug="bad", transport="sse", command="echo")
    )
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()

    db_session.add(
        McpServer(
            name="HTTP missing url",
            slug="http_missing_url",
            transport="streamable_http",
            command=None,
            url=None,
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()

    db_session.add(
        McpServer(
            name="Stdio missing cmd",
            slug="stdio_missing_cmd",
            transport="stdio",
            command=None,
            url=None,
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()

    thread = Thread(title="Tool status check")
    msg = Message(role="assistant", blocks=[])
    thread.messages.append(msg)
    db_session.add(thread)
    await db_session.flush()

    db_session.add(
        ToolCall(
            message_id=msg.id,
            server_name="Test",
            tool_name="echo",
            arguments={},
            status="bogus",
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()
