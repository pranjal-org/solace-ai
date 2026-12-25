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


async def test_search_matches_titles_and_messages_with_escaped_wildcards(
    db_session: AsyncSession,
) -> None:
    t_title = Thread(title="FastAPI Architecture")
    t_msg = Thread(title="General")
    t_msg.messages.append(Message(role="user", content="How do I tune 100%_coverage?"))
    t_other = Thread(title="Cooking")
    t_other.messages.append(Message(role="user", content="100X coverage"))
    db_session.add_all([t_title, t_msg, t_other])
    await db_session.commit()

    by_title = await threads_repo.list_threads(db_session, query="fastapi")
    assert [t.title for t in by_title.items] == ["FastAPI Architecture"]

    by_wildcard = await threads_repo.list_threads(db_session, query="100%_")
    assert [t.title for t in by_wildcard.items] == ["General"]


async def test_list_thread_messages_ordering_and_missing_thread(
    db_session: AsyncSession,
) -> None:
    assert await threads_repo.list_thread_messages(db_session, uuid.uuid4()) is None

    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    thread = Thread(title="Ordered chat")
    thread.messages.extend(
        [
            Message(role="user", content="First", created_at=base),
            Message(
                role="assistant",
                content="Second",
                created_at=base + timedelta(seconds=1),
            ),
            Message(
                role="user",
                content="Third",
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
    assert [m.content for m in page.items] == ["First", "Second"]
