from sqlalchemy.ext.asyncio import AsyncSession

from solace.db.models import Message, Thread
from solace.repositories import mcp as mcp_repo


async def test_server_crud_and_unique_slugs(db_session: AsyncSession) -> None:
    first = await mcp_repo.create_server(
        db_session,
        name="Local Notes!",
        transport="stdio",
        command="npx",
        args=["-y", "server"],
        env={"SECRET": "top-secret"},
        enabled=True,
    )
    second = await mcp_repo.create_server(
        db_session,
        name="Local Notes?",
        transport="stdio",
        command="npx",
        args=[],
        env={},
        enabled=False,
    )

    assert first.slug == "local_notes"
    assert second.slug == "local_notes_2"

    servers = await mcp_repo.list_servers(db_session)
    assert [s.id for s in servers] == [first.id, second.id]

    # Updating without env preserves existing secrets.
    updated = await mcp_repo.update_server(db_session, first.id, enabled=False)
    assert updated is not None
    assert updated.enabled is False
    assert updated.env == {"SECRET": "top-secret"}

    assert await mcp_repo.delete_server(db_session, second.id) is True
    assert await mcp_repo.get_server(db_session, second.id) is None


async def test_approval_rules_idempotency_and_cascade_delete(
    db_session: AsyncSession,
) -> None:
    server = await mcp_repo.create_server(
        db_session,
        name="Filesystem",
        transport="stdio",
        command="npx",
        args=[],
        env={},
    )
    rule_1 = await mcp_repo.add_approval_rule(db_session, server.id, "read_file")
    rule_2 = await mcp_repo.add_approval_rule(db_session, server.id, "read_file")
    assert rule_1.id == rule_2.id
    assert await mcp_repo.has_approval_rule(db_session, server.id, "read_file") is True
    assert await mcp_repo.has_approval_rule(db_session, server.id, "delete_file") is False

    rules = await mcp_repo.list_approval_rules(db_session)
    assert len(rules) == 1
    assert rules[0].server_name == "Filesystem"

    await mcp_repo.delete_server(db_session, server.id)
    assert await mcp_repo.list_approval_rules(db_session) == []


async def test_tool_calls_batch_loader_and_set_null_on_server_delete(
    db_session: AsyncSession,
) -> None:
    server = await mcp_repo.create_server(
        db_session,
        name="Echo",
        transport="stdio",
        command="python3",
        args=[],
        env={},
    )
    thread = Thread(title="Tool thread")
    msg = Message(role="assistant", content="")
    thread.messages.append(msg)
    db_session.add(thread)
    await db_session.flush()

    tc = await mcp_repo.create_tool_call(
        db_session,
        message_id=msg.id,
        mcp_server_id=server.id,
        server_name=server.name,
        tool_name="echo",
        arguments={"text": "hi"},
        status="pending_approval",
    )
    await mcp_repo.update_tool_call(
        db_session,
        tc.id,
        status="complete",
        result="hi",
    )

    # Deleting server preserves tool call history snapshot with mcp_server_id=None.
    msg_id = msg.id
    await mcp_repo.delete_server(db_session, server.id)
    # Expire identity-map cache (test session uses expire_on_commit=False) so
    # Postgres' ON DELETE SET NULL change is read fresh from the database.
    db_session.expire_all()
    grouped = await mcp_repo.list_tool_calls_for_messages(db_session, [msg_id])
    assert len(grouped[msg_id]) == 1
    loaded = grouped[msg_id][0]
    assert loaded.mcp_server_id is None
    assert loaded.server_name == "Echo"
    assert loaded.status == "complete"
    assert loaded.result == "hi"
    assert loaded.completed_at is not None
