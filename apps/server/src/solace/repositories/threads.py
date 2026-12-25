import uuid

from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from solace.db.base import utc_now
from solace.db.models import DEFAULT_THREAD_TITLE, Message, Thread
from solace.schemas.threads import (
    MessageListResponse,
    MessageResponse,
    ThreadListResponse,
    ThreadResponse,
)


def _escape_like(value: str) -> str:
    """Escape SQL LIKE wildcard characters so user input matches literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def create_thread(
    session: AsyncSession,
    title: str | None = None,
) -> ThreadResponse:
    """Create a new thread and persist it to the database.

    Args:
        session: Active async database session.
        title: Optional initial title. When omitted or blank, defaults to
            ``DEFAULT_THREAD_TITLE`` with ``title_is_auto=True``.

    Returns:
        Summary representation of the newly created thread.
    """
    clean_title = title.strip() if title else ""
    now = utc_now()
    thread = Thread(
        title=clean_title or DEFAULT_THREAD_TITLE,
        title_is_auto=not bool(clean_title),
        created_at=now,
        updated_at=now,
    )
    session.add(thread)
    await session.commit()
    await session.refresh(thread)
    return ThreadResponse.model_validate(thread)


async def list_threads(
    session: AsyncSession,
    query: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> ThreadListResponse:
    """List threads ordered by most recent activity, with optional search.

    Args:
        session: Active async database session.
        query: Optional case-insensitive substring filter applied across thread
            titles and message content. SQL LIKE wildcards are matched literally.
        limit: Maximum number of threads to return.
        offset: Number of matching threads to skip for pagination.

    Returns:
        Paginated list of matching thread summaries ordered by
        ``updated_at DESC, id DESC``.
    """
    # 1. Build optional search filter (matches thread title OR any message in the thread).
    filters = []
    if query is not None and query.strip():
        # Escape %, _, and \ so user input is treated as literal text, not SQL wildcards.
        pattern = f"%{_escape_like(query.strip())}%"
        message_match = exists(
            select(Message.id).where(
                Message.thread_id == Thread.id,
                Message.content.ilike(pattern, escape="\\"),
            )
        )
        filters.append(or_(Thread.title.ilike(pattern, escape="\\"), message_match))

    # 2. Count total matching threads across all pages (used for pagination metadata).
    total_stmt = select(func.count(Thread.id))
    if filters:
        total_stmt = total_stmt.where(*filters)
    total = int((await session.execute(total_stmt)).scalar_one())

    # 3. Fetch the requested page of threads, sorted by most recent activity
    #    (tie-break by id for stable pagination).
    rows_stmt = select(Thread)
    if filters:
        rows_stmt = rows_stmt.where(*filters)

    rows_stmt = (
        rows_stmt.order_by(Thread.updated_at.desc(), Thread.id.desc())
        .limit(limit)
        .offset(offset)
    )

    # 4. Execute query and convert ORM rows into Pydantic response models.
    threads = (await session.execute(rows_stmt)).scalars().all()
    items = [ThreadResponse.model_validate(thread) for thread in threads]
    return ThreadListResponse(items=items, total=total, limit=limit, offset=offset)


async def get_thread(
    session: AsyncSession,
    thread_id: uuid.UUID,
) -> ThreadResponse | None:
    """Fetch a single thread summary by ID.

    Args:
        session: Active async database session.
        thread_id: Unique identifier of the thread to fetch.

    Returns:
        The thread summary if found, otherwise ``None``.
    """
    thread = await session.get(Thread, thread_id)
    if thread is None:
        return None
    return ThreadResponse.model_validate(thread)


async def list_thread_messages(
    session: AsyncSession,
    thread_id: uuid.UUID,
    limit: int = 100,
    offset: int = 0,
) -> MessageListResponse | None:
    """List messages in a thread ordered chronologically.

    Args:
        session: Active async database session.
        thread_id: Unique identifier of the parent thread.
        limit: Maximum number of messages to return.
        offset: Number of messages to skip for pagination.

    Returns:
        Paginated message list ordered by ``created_at ASC, id ASC``, or
        ``None`` if the parent thread does not exist.
    """
    thread_exists = (
        await session.execute(select(Thread.id).where(Thread.id == thread_id))
    ).scalar_one_or_none()
    if thread_exists is None:
        return None

    total = int(
        (
            await session.execute(
                select(func.count(Message.id)).where(Message.thread_id == thread_id)
            )
        ).scalar_one()
    )

    stmt = (
        select(Message)
        .where(Message.thread_id == thread_id)
        .order_by(Message.created_at.asc(), Message.id.asc())
        .limit(limit)
        .offset(offset)
    )
    messages = (await session.execute(stmt)).scalars().all()
    return MessageListResponse(
        items=[MessageResponse.model_validate(msg) for msg in messages],
        total=total,
        limit=limit,
        offset=offset,
    )


async def modify_thread(
    session: AsyncSession,
    thread_id: uuid.UUID,
    title: str,
) -> ThreadResponse | None:
    """Rename a thread, disable auto-titling, and bump ``updated_at``.

    Args:
        session: Active async database session.
        thread_id: Unique identifier of the thread to update.
        title: New non-empty thread title.

    Returns:
        Updated thread summary if found, otherwise ``None``.
    """
    thread = await session.get(Thread, thread_id)
    if thread is None:
        return None

    thread.title = title
    thread.title_is_auto = False
    thread.updated_at = utc_now()
    await session.commit()
    await session.refresh(thread)
    return ThreadResponse.model_validate(thread)


async def delete_thread(
    session: AsyncSession,
    thread_id: uuid.UUID,
) -> bool:
    """Delete a thread and cascade-delete all of its messages.

    Args:
        session: Active async database session.
        thread_id: Unique identifier of the thread to delete.

    Returns:
        ``True`` if the thread existed and was deleted, ``False`` otherwise.
    """
    thread = await session.get(Thread, thread_id)
    if thread is None:
        return False

    await session.delete(thread)
    await session.commit()
    return True
