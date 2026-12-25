from sqlalchemy import inspect, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from solace.db.models import Message, Thread


async def test_alembic_creates_expected_tables(test_engine: AsyncEngine) -> None:
    async with test_engine.connect() as conn:
        table_names = await conn.run_sync(
            lambda sync_conn: set(inspect(sync_conn).get_table_names())
        )
    assert {"threads", "messages", "alembic_version"}.issubset(table_names)


async def test_database_connectivity(db_session: AsyncSession) -> None:
    result = await db_session.execute(text("SELECT 1"))
    assert result.scalar_one() == 1


async def test_delete_thread_cascades_messages(db_session: AsyncSession) -> None:
    thread = Thread(title="Cascade test")
    thread.messages.append(Message(role="user", content="Hello"))
    thread.messages.append(Message(role="assistant", content="Hi there"))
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
