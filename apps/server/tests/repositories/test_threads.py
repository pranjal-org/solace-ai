import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from solace.db.models import Message, Thread
from solace.repositories import threads as threads_repo


async def test_create_list_get_modify_delete_thread(
    db_session: AsyncSession,
) -> None:
    created = await threads_repo.create_thread(db_session)
    assert created.title == "New chat"
    assert created.title_is_auto is True

    fetched = await threads_repo.get_thread(db_session, created.id)
    assert fetched is not None
    assert fetched.id == created.id

    renamed = await threads_repo.modify_thread(db_session, created.id, "Renamed")
    assert renamed is not None
    assert renamed.title == "Renamed"
    assert renamed.title_is_auto is False

    listing = await threads_repo.list_threads(db_session)
    assert listing.total == 1
    assert listing.items[0].id == created.id

    assert await threads_repo.delete_thread(db_session, created.id) is True
    assert await threads_repo.delete_thread(db_session, created.id) is False
    assert await threads_repo.get_thread(db_session, created.id) is None


async def test_list_threads_ordering_and_pagination(
    db_session: AsyncSession,
) -> None:
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    t1 = Thread(title="Oldest", created_at=base, updated_at=base)
    t2 = Thread(
        title="Middle",
        created_at=base + timedelta(minutes=1),
        updated_at=base + timedelta(minutes=1),
    )
    t3 = Thread(
        title="Newest",
        created_at=base + timedelta(minutes=2),
        updated_at=base + timedelta(minutes=2),
    )
    db_session.add_all([t1, t2, t3])
    await db_session.commit()

    page = await threads_repo.list_threads(db_session, limit=2, offset=0)
    assert page.total == 3
    assert [t.title for t in page.items] == ["Newest", "Middle"]

    page2 = await threads_repo.list_threads(db_session, limit=2, offset=2)
    assert page2.total == 3
    assert [t.title for t in page2.items] == ["Oldest"]


async def test_search_matches_titles_only_with_escaped_wildcards(
    db_session: AsyncSession,
) -> None:
    t_title = Thread(title="FastAPI Architecture")
    t_wildcard = Thread(title="Coverage 100%_target")
    t_msg = Thread(title="General")
    t_msg.messages.append(
        Message(role="user", blocks=[{"type": "text", "text": "Secret body keyword"}])
    )
    t_other = Thread(title="Coverage 100Xtarget")
    db_session.add_all([t_title, t_wildcard, t_msg, t_other])
    await db_session.commit()

    by_title = await threads_repo.list_threads(db_session, query="fastapi")
    assert [t.title for t in by_title.items] == ["FastAPI Architecture"]

    by_wildcard = await threads_repo.list_threads(db_session, query="100%_")
    assert [t.title for t in by_wildcard.items] == ["Coverage 100%_target"]

    # Search does NOT match message body text.
    by_body = await threads_repo.list_threads(db_session, query="Secret body keyword")
    assert by_body.items == []


async def test_list_thread_messages_ordering_and_missing_thread(
    db_session: AsyncSession,
) -> None:
    assert await threads_repo.list_thread_messages(db_session, uuid.uuid4()) is None

    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    thread = Thread(title="Ordered chat")
    thread.messages.extend(
        [
            Message(role="user", blocks=[{"type": "text", "text": "First"}], created_at=base),
            Message(
                role="assistant",
                blocks=[{"type": "text", "text": "Second"}],
                created_at=base + timedelta(seconds=1),
            ),
            Message(
                role="user",
                blocks=[{"type": "text", "text": "Third"}],
                created_at=base + timedelta(seconds=2),
            ),
        ]
    )
    db_session.add(thread)
    await db_session.commit()

    detail = await threads_repo.get_thread(db_session, thread.id)
    assert detail is not None
    assert detail.title == "Ordered chat"

    page = await threads_repo.list_thread_messages(
        db_session, thread.id, limit=2, offset=0
    )
    assert page is not None
    assert page.total == 3
    assert [threads_repo.extract_text(m.blocks) for m in page.items] == [
        "First",
        "Second",
    ]


def test_generate_auto_title_cleans_and_truncates() -> None:
    assert threads_repo.generate_auto_title("   \n\t  ") == "New chat"
    assert (
        threads_repo.generate_auto_title('  "How does\nasyncpg   work?"  ')
        == "How does asyncpg work"
    )
    long_prompt = (
        "Please explain how PostgreSQL MVCC handles concurrent writes safely in production"
    )
    auto_title = threads_repo.generate_auto_title(long_prompt)
    assert len(auto_title) <= 50
    assert auto_title.endswith("…")


async def test_prepare_finalize_turn_auto_title_and_history_filtering(
    db_session: AsyncSession,
) -> None:
    assert (
        await threads_repo.prepare_message_turn(
            db_session, uuid.uuid4(), "Hello", "gemini-3.1-flash-lite"
        )
        is None
    )

    thread = await threads_repo.create_thread(db_session)
    turn1 = await threads_repo.prepare_message_turn(
        db_session,
        thread.id,
        "Explain FastAPI SSE streaming",
        "gemini-3.1-flash-lite",
    )
    assert turn1 is not None
    assert turn1.should_auto_title is True
    assert [(t.role, t.content) for t in turn1.history] == [
        ("user", "Explain FastAPI SSE streaming")
    ]

    # Mark first turn as failed empty error — should be skipped in future LLM history.
    await threads_repo.finalize_assistant_message(
        db_session,
        turn1.assistant_message_id,
        blocks=[],
        status="error",
    )

    # Manually rename thread, then verify update_auto_title and turn2 respect it.
    await threads_repo.modify_thread(db_session, thread.id, "Custom title")
    assert await threads_repo.update_auto_title(db_session, thread.id, "Ignored") is None
    turn2 = await threads_repo.prepare_message_turn(
        db_session,
        thread.id,
        "Try again please",
        "gemini-3.1-flash-lite",
    )
    assert turn2 is not None
    assert turn2.should_auto_title is False
    assert [(t.role, t.content) for t in turn2.history] == [
        ("user", "Explain FastAPI SSE streaming"),
        ("user", "Try again please"),
    ]

    await threads_repo.finalize_assistant_message(
        db_session,
        turn2.assistant_message_id,
        blocks=[
            {"type": "thinking", "text": "Thinking briefly"},
            {"type": "text", "text": "Sure!"},
        ],
        status="complete",
        input_tokens=20,
        output_tokens=10,
        thinking_tokens=5,
        estimated_cost_usd=0.0001,
    )

    usage = await threads_repo.get_thread_usage(db_session, thread.id)
    assert usage is not None
    assert usage.input_tokens == 20
    assert usage.output_tokens == 10
    assert usage.thinking_tokens == 5
    assert usage.total_tokens == 35
    assert usage.estimated_cost_usd == 0.0001
    assert usage.unpriced_messages == 0
