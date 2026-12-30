import asyncio
from collections.abc import AsyncGenerator, Sequence

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from solace.providers.base import (
    ChatTurn,
    LLMProvider,
    ProviderError,
    StreamEvent,
    TextDeltaEvent,
    ThinkingDeltaEvent,
    ToolDefinition,
    UsageEvent,
    UsageStats,
)
from solace.repositories import threads as threads_repo
from solace.services.chat import stream_chat_turn
from solace.services.runs import RunRegistry


class _StubProvider(LLMProvider):
    name = "stub"
    model = "gemini-3.1-flash-lite"

    def __init__(
        self,
        events: list[StreamEvent],
        *,
        error: Exception | None = None,
    ) -> None:
        self._events = events
        self._error = error

    async def stream_chat(
        self,
        messages: Sequence[ChatTurn],
        cancel_event: asyncio.Event,
        tools: Sequence[ToolDefinition] | None = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        for event in self._events:
            if cancel_event.is_set():
                return
            yield event
        if self._error is not None:
            raise self._error


async def test_stream_chat_turn_persists_content_thinking_and_usage(
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    session_factory = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    thread = await threads_repo.create_thread(db_session)
    prepared = await threads_repo.prepare_message_turn(
        db_session,
        thread.id,
        content="Explain streams",
        model="gemini-3.1-flash-lite",
    )
    assert prepared is not None

    provider = _StubProvider(
        [
            ThinkingDeltaEvent(text="Step 1"),
            TextDeltaEvent(text="Answer"),
            UsageEvent(
                usage=UsageStats(input_tokens=10, output_tokens=5, thinking_tokens=2)
            ),
        ]
    )
    registry = RunRegistry()

    items = [
        item
        async for item in stream_chat_turn(
            thread_id=thread.id,
            prepared=prepared,
            provider=provider,
            run_registry=registry,
            session_factory=session_factory,
        )
    ]

    assert [item.event for item in items] == [
        "meta",
        "title",
        "thinking_delta",
        "text_delta",
        "usage",
        "done",
    ]
    assert registry._events == {}

    messages = await threads_repo.list_thread_messages(db_session, thread.id)
    assert messages is not None
    assistant = messages.items[1]
    assert assistant.blocks == [
        {"type": "thinking", "text": "Step 1"},
        {"type": "text", "text": "Answer"},
    ]
    assert assistant.status == "complete"
    assert assistant.input_tokens == 10


async def test_stream_chat_turn_exposes_raw_error_when_unsanitized(
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    session_factory = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    thread = await threads_repo.create_thread(db_session)
    prepared = await threads_repo.prepare_message_turn(
        db_session,
        thread.id,
        content="Fail please",
        model="gemini-3.1-flash-lite",
    )
    assert prepared is not None

    provider = _StubProvider([], error=ProviderError("detailed local error"))
    items = [
        item
        async for item in stream_chat_turn(
            thread_id=thread.id,
            prepared=prepared,
            provider=provider,
            run_registry=RunRegistry(),
            session_factory=session_factory,
            sanitize_errors=False,
        )
    ]
    assert items[-1].event == "error"
    assert items[-1].data["detail"] == "detailed local error"

    messages = await threads_repo.list_thread_messages(db_session, thread.id)
    assert messages is not None
    assert messages.items[1].status == "error"
