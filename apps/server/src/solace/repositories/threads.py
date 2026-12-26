import re
import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from solace.db.base import utc_now
from solace.db.models import (
    DEFAULT_THREAD_TITLE,
    TITLE_MAX_LENGTH,
    Message,
    MessageStatus,
    Thread,
)
from solace.providers.base import ChatTurn
from solace.repositories import mcp as mcp_repo
from solace.schemas.threads import (
    MessageListResponse,
    MessageResponse,
    ThreadListResponse,
    ThreadResponse,
    ThreadUsageResponse,
)

_WHITESPACE_RE = re.compile(r"\s+")
_WRAPPING_QUOTES = "\"'`“”‘’"
_TRAILING_PUNCTUATION = ".,;:!?-"


@dataclass(frozen=True, slots=True)
class PreparedTurn:
    """Artifacts created by ``prepare_message_turn`` before streaming begins."""

    user_message_id: uuid.UUID
    assistant_message_id: uuid.UUID
    history: list[ChatTurn]
    auto_title: str | None


def generate_auto_title(
    first_user_message: str,
    max_length: int = TITLE_MAX_LENGTH,
) -> str:
    """Derive a concise thread title from the first user message (Option A).

    Collapses whitespace/newlines, strips wrapping quotes and noisy trailing
    punctuation, and truncates on a word boundary when possible.

    Args:
        first_user_message: Raw text of the thread's first user message.
        max_length: Maximum allowed title length (defaults to ``TITLE_MAX_LENGTH``).

    Returns:
        A clean title of at most ``max_length`` characters, or
        ``DEFAULT_THREAD_TITLE`` if the message contains no usable text.
    """
    collapsed = _WHITESPACE_RE.sub(" ", first_user_message).strip()
    cleaned = collapsed.strip(_WRAPPING_QUOTES).rstrip(_TRAILING_PUNCTUATION).strip()
    if not cleaned:
        return DEFAULT_THREAD_TITLE

    if len(cleaned) <= max_length:
        return cleaned

    if max_length <= 1:
        return cleaned[:max_length]

    # Reserve 1 character for the ellipsis and prefer breaking on a word boundary.
    budget = max_length - 1
    truncated = cleaned[:budget]
    last_space = truncated.rfind(" ")
    if last_space >= budget // 2:
        truncated = truncated[:last_space]

    truncated = truncated.rstrip(_TRAILING_PUNCTUATION + " ")
    if not truncated:
        truncated = cleaned[:budget].rstrip()
    return f"{truncated}…"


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
    tool_calls_by_msg = await mcp_repo.list_tool_calls_for_messages(
        session, [msg.id for msg in messages]
    )
    items: list[MessageResponse] = []
    for msg in messages:
        response = MessageResponse.model_validate(msg)
        response.tool_calls = tool_calls_by_msg.get(msg.id, [])
        items.append(response)
    return MessageListResponse(
        items=items,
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


async def prepare_message_turn(
    session: AsyncSession,
    thread_id: uuid.UUID,
    content: str,
    model: str,
) -> PreparedTurn | None:
    """Persist a new user message and assistant draft before streaming starts.

    Args:
        session: Active async database session.
        thread_id: Parent thread identifier.
        content: Validated non-empty user message text.
        model: Active LLM model identifier recorded on the assistant draft.

    Returns:
        ``PreparedTurn`` containing inserted message IDs, multi-turn history,
        and the new title if Option A auto-titling ran, or ``None`` if the
        parent thread does not exist.
    """
    thread = await session.get(Thread, thread_id)
    if thread is None:
        return None

    # 1. Load existing thread messages chronologically to build LLM context.
    existing_stmt = (
        select(Message)
        .where(Message.thread_id == thread_id)
        .order_by(Message.created_at.asc(), Message.id.asc())
    )
    existing_messages = (await session.execute(existing_stmt)).scalars().all()

    has_prior_user_message = any(msg.role == "user" for msg in existing_messages)

    # Skip empty error/streaming drafts so failed attempts do not pollute context.
    history: list[ChatTurn] = []
    for msg in existing_messages:
        if msg.role == "assistant" and (
            msg.status == "error" or not msg.content.strip()
        ):
            continue
        history.append(ChatTurn(role=msg.role, content=msg.content))  # type: ignore[arg-type]

    # 2. Apply Option A auto-title only on the first user turn when allowed.
    auto_title: str | None = None
    if thread.title_is_auto and not has_prior_user_message:
        candidate_title = generate_auto_title(content)
        thread.title = candidate_title
        auto_title = candidate_title

    # 3. Insert the user message and an assistant draft (status='streaming')
    #    so the SSE meta event has a stable DB message ID immediately.
    #    Offset the assistant timestamp by 1µs so chronological ordering
    #    always places the user turn before its assistant reply.
    now = utc_now()
    user_msg = Message(
        thread_id=thread_id,
        role="user",
        content=content,
        status="complete",
        created_at=now,
    )
    assistant_msg = Message(
        thread_id=thread_id,
        role="assistant",
        content="",
        status="streaming",
        model=model,
        created_at=now + timedelta(microseconds=1),
    )
    thread.updated_at = now
    session.add_all([user_msg, assistant_msg])
    await session.commit()

    # Ensure the user turn appears at the end of history passed to the provider.
    history.append(ChatTurn(role="user", content=content))
    return PreparedTurn(
        user_message_id=user_msg.id,
        assistant_message_id=assistant_msg.id,
        history=history,
        auto_title=auto_title,
    )


async def finalize_assistant_message(
    session: AsyncSession,
    message_id: uuid.UUID,
    *,
    content: str,
    thinking: str | None,
    status: MessageStatus,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    thinking_tokens: int | None = None,
    estimated_cost_usd: float | None = None,
) -> None:
    """Persist final streamed content, status, and usage on an assistant message.

    Args:
        session: Active async database session.
        message_id: Identifier of the assistant draft row to update.
        content: Accumulated assistant response text (may be partial on cancel/error).
        thinking: Accumulated reasoning text, or ``None`` if none was emitted.
        status: Terminal message status (``complete`` | ``cancelled`` | ``error``).
        input_tokens: Prompt token count reported by the provider.
        output_tokens: Visible candidate token count reported by the provider.
        thinking_tokens: Reasoning token count reported by the provider.
        estimated_cost_usd: Computed USD cost snapshot, or ``None`` if unavailable.
    """
    message = await session.get(Message, message_id)
    if message is None:
        return

    message.content = content
    message.thinking = thinking
    message.status = status
    message.input_tokens = input_tokens
    message.output_tokens = output_tokens
    message.thinking_tokens = thinking_tokens
    message.estimated_cost_usd = estimated_cost_usd

    thread = await session.get(Thread, message.thread_id)
    if thread is not None:
        thread.updated_at = utc_now()

    await session.commit()


async def get_thread_usage(
    session: AsyncSession,
    thread_id: uuid.UUID,
) -> ThreadUsageResponse | None:
    """Aggregate token usage and estimated cost across assistant messages in a thread.

    Args:
        session: Active async database session.
        thread_id: Target thread identifier.

    Returns:
        Aggregated usage totals for the thread, or ``None`` if the thread
        does not exist.
    """
    thread_exists = (
        await session.execute(select(Thread.id).where(Thread.id == thread_id))
    ).scalar_one_or_none()
    if thread_exists is None:
        return None

    stmt = select(
        func.coalesce(func.sum(Message.input_tokens), 0),
        func.coalesce(func.sum(Message.output_tokens), 0),
        func.coalesce(func.sum(Message.thinking_tokens), 0),
        func.coalesce(func.sum(Message.estimated_cost_usd), 0.0),
        func.count(Message.id).filter(
            Message.role == "assistant",
            Message.status.in_(("complete", "cancelled")),
            Message.estimated_cost_usd.is_(None),
        ),
    ).where(
        Message.thread_id == thread_id,
        Message.role == "assistant",
    )
    input_tokens, output_tokens, thinking_tokens, estimated_cost, unpriced = (
        await session.execute(stmt)
    ).one()

    input_total = int(input_tokens)
    output_total = int(output_tokens)
    thinking_total = int(thinking_tokens)

    return ThreadUsageResponse(
        thread_id=thread_id,
        input_tokens=input_total,
        output_tokens=output_total,
        thinking_tokens=thinking_total,
        total_tokens=input_total + output_total + thinking_total,
        estimated_cost_usd=float(estimated_cost),
        unpriced_messages=int(unpriced),
    )
