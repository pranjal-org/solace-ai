import asyncio
import uuid
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solace.db.models import MessageStatus
from solace.providers.base import (
    LLMProvider,
    ProviderError,
    TextDeltaEvent,
    ThinkingDeltaEvent,
    UsageEvent,
    UsageStats,
)
from solace.providers.pricing import estimate_cost_usd
from solace.repositories import threads as threads_repo
from solace.repositories.threads import PreparedTurn
from solace.services.runs import RunRegistry

_GENERIC_ERROR_DETAIL = "Failed to generate response"


@dataclass(frozen=True, slots=True)
class ChatStreamItem:
    """Transport-agnostic event emitted during a streamed chat turn."""

    event: str
    data: dict[str, Any]


async def _persist_final_message(
    session_factory: async_sessionmaker[AsyncSession],
    message_id: uuid.UUID,
    *,
    content: str,
    thinking: str | None,
    final_status: MessageStatus,
    usage: UsageStats | None,
    estimated_cost: float | None,
) -> None:
    """Persist final assistant message state inside a short-lived DB session."""
    async with session_factory() as finalize_session:
        await threads_repo.finalize_assistant_message(
            finalize_session,
            message_id,
            content=content,
            thinking=thinking,
            status=final_status,
            input_tokens=usage.input_tokens if usage is not None else None,
            output_tokens=usage.output_tokens if usage is not None else None,
            thinking_tokens=usage.thinking_tokens if usage is not None else None,
            estimated_cost_usd=estimated_cost,
        )


async def stream_chat_turn(
    *,
    thread_id: uuid.UUID,
    prepared: PreparedTurn,
    provider: LLMProvider,
    run_registry: RunRegistry,
    session_factory: async_sessionmaker[AsyncSession],
    sanitize_errors: bool = False,
) -> AsyncGenerator[ChatStreamItem, None]:
    """Orchestrate a streaming assistant turn with cancellation and persistence.

    Registers the run for mid-stream cancellation, forwards normalized provider
    events, calculates estimated cost from reported usage, and always persists
    the terminal message state in a short-lived DB session (even on disconnect).

    Args:
        thread_id: Identifier of the parent conversation thread.
        prepared: Inserted message IDs, history, and optional auto-title created
            before streaming begins.
        provider: Active ``LLMProvider`` instance.
        run_registry: Registry tracking cancellable in-flight runs.
        session_factory: Async session factory used for final persistence.
        sanitize_errors: When ``True`` (e.g., ``hosted`` mode), replace raw
            error messages with a generic failure detail.

    Yields:
        ``ChatStreamItem`` objects representing ``meta``, optional ``title``,
        ``thinking_delta``, ``text_delta``, optional ``usage``, and terminal
        ``done`` or ``error`` events.
    """
    run_id = uuid.uuid4()
    cancel_event = run_registry.register(run_id)

    text_parts: list[str] = []
    thinking_parts: list[str] = []
    usage: UsageStats | None = None
    estimated_cost: float | None = None
    final_status: MessageStatus = "complete"
    error_detail: str | None = None
    finalized = False

    try:
        # 1. Emit initial metadata and optional auto-title immediately.
        yield ChatStreamItem(
            event="meta",
            data={
                "run_id": str(run_id),
                "thread_id": str(thread_id),
                "user_message_id": str(prepared.user_message_id),
                "assistant_message_id": str(prepared.assistant_message_id),
                "model": provider.model,
            },
        )
        if prepared.auto_title is not None:
            yield ChatStreamItem(
                event="title",
                data={
                    "thread_id": str(thread_id),
                    "title": prepared.auto_title,
                },
            )

        # 2. Stream normalized events from the active LLM provider.
        async for event in provider.stream_chat(prepared.history, cancel_event):
            if isinstance(event, ThinkingDeltaEvent):
                thinking_parts.append(event.text)
                yield ChatStreamItem(event="thinking_delta", data={"delta": event.text})
            elif isinstance(event, TextDeltaEvent):
                text_parts.append(event.text)
                yield ChatStreamItem(event="text_delta", data={"delta": event.text})
            elif isinstance(event, UsageEvent):
                usage = event.usage

            if cancel_event.is_set():
                final_status = "cancelled"
                break

        if cancel_event.is_set():
            final_status = "cancelled"
    except asyncio.CancelledError:
        final_status = "cancelled"
        raise
    except ProviderError as exc:
        final_status = "error"
        error_detail = _GENERIC_ERROR_DETAIL if sanitize_errors else exc.message
    except Exception as exc:
        final_status = "error"
        error_detail = (
            _GENERIC_ERROR_DETAIL
            if sanitize_errors
            else (str(exc) or _GENERIC_ERROR_DETAIL)
        )
    finally:
        run_registry.unregister(run_id)
        if usage is not None:
            estimated_cost = estimate_cost_usd(
                provider.model,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                thinking_tokens=usage.thinking_tokens,
            )
        content = "".join(text_parts)
        thinking = "".join(thinking_parts) or None
        # Shield DB finalization so abrupt client disconnects still save partial text.
        await asyncio.shield(
            _persist_final_message(
                session_factory,
                prepared.assistant_message_id,
                content=content,
                thinking=thinking,
                final_status=final_status,
                usage=usage,
                estimated_cost=estimated_cost,
            )
        )
        finalized = True

    # 3. Emit terminal usage and completion/error events after persistence succeeds.
    if finalized:
        if usage is not None and final_status != "error":
            yield ChatStreamItem(
                event="usage",
                data={
                    "input_tokens": usage.input_tokens,
                    "output_tokens": usage.output_tokens,
                    "thinking_tokens": usage.thinking_tokens,
                    "total_tokens": usage.total_tokens,
                    "estimated_cost_usd": estimated_cost,
                },
            )
        if final_status == "error":
            yield ChatStreamItem(
                event="error",
                data={
                    "run_id": str(run_id),
                    "message_id": str(prepared.assistant_message_id),
                    "detail": error_detail or _GENERIC_ERROR_DETAIL,
                },
            )
        else:
            yield ChatStreamItem(
                event="done",
                data={
                    "run_id": str(run_id),
                    "message_id": str(prepared.assistant_message_id),
                    "status": final_status,
                },
            )
