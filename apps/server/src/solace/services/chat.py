import asyncio
import time
import uuid
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from typing import Any

import logfire
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solace.db.models import MessageStatus, ToolCallStatus
from solace.providers.base import (
    ChatTurn,
    LLMProvider,
    ProviderError,
    TextDeltaEvent,
    ThinkingDeltaEvent,
    ToolCallEvent,
    ToolCallRequest,
    ToolDefinition,
    ToolResultItem,
    UsageEvent,
    UsageStats,
)
from solace.providers.pricing import estimate_cost_usd
from solace.repositories import mcp as mcp_repo
from solace.repositories import threads as threads_repo
from solace.repositories.threads import PreparedTurn
from solace.services.approvals import ApprovalRegistry
from solace.services.mcp_manager import McpConnectionError, McpManager
from solace.services.runs import RunRegistry

_GENERIC_ERROR_DETAIL = "Failed to generate response"
_DEFAULT_TOOL_RESULT_MAX_CHARS = 45_000
_DENIED_TOOL_MESSAGE = "User denied permission to execute this tool."
_PLAN_APPROVAL_INSTRUCTION = (
    "Output ONLY a short research plan (max 6 bullet points) listing the 2-3 "
    "search angles/queries you will run and the key facts you will verify.\n"
    "STOP immediately after the plan. Do NOT write a report, Summary, findings, "
    "or answers yet."
)


@dataclass(frozen=True, slots=True)
class ChatStreamItem:
    """Transport-agnostic event emitted during a streamed chat turn."""

    event: str
    data: dict[str, Any]


def _truncate_tool_result(text: str, max_chars: int) -> str:
    """Truncate oversized tool output while noting how many characters were omitted."""
    if len(text) <= max_chars:
        return text
    omitted = len(text) - max_chars
    return f"{text[:max_chars]}\n\n[truncated — {omitted} chars omitted]"


def _append_block_text(
    blocks: list[dict[str, Any]],
    kind: str,
    delta: str,
) -> None:
    """Append streamed text or thinking delta into the ordered ``blocks`` list."""
    if not delta:
        return
    if blocks and blocks[-1].get("type") == kind:
        blocks[-1]["text"] += delta
    else:
        blocks.append({"type": kind, "text": delta})


def _append_tool_block(
    blocks: list[dict[str, Any]],
    tool_call_id: str,
) -> None:
    """Append a ``tool_call`` reference block once (deduped across approval/start)."""
    if any(
        b.get("type") == "tool_call" and b.get("tool_call_id") == tool_call_id
        for b in blocks
    ):
        return
    blocks.append({"type": "tool_call", "tool_call_id": tool_call_id})


async def _generate_llm_title(
    provider: LLMProvider,
    user_message: str,
) -> str:
    """Ask the LLM for a concise 3–6 word thread title, falling back to truncation."""
    prompt = (
        "Generate a concise 3 to 6 word title (maximum 50 characters, no quotes, "
        "no trailing period, plain text only) summarizing this user message:\n\n"
        f"{user_message[:500]}"
    )
    parts: list[str] = []
    local_cancel = asyncio.Event()
    try:
        async def _collect() -> None:
            async for event in provider.stream_chat(
                [ChatTurn(role="user", content=prompt)],
                local_cancel,
                tools=None,
            ):
                if isinstance(event, TextDeltaEvent):
                    parts.append(event.text)

        await asyncio.wait_for(_collect(), timeout=15.0)
    except Exception:
        return threads_repo.generate_auto_title(user_message)
    finally:
        local_cancel.set()

    candidate = "".join(parts).strip()
    if not candidate:
        return threads_repo.generate_auto_title(user_message)
    return threads_repo.generate_auto_title(candidate)


async def _persist_final_message(
    session_factory: async_sessionmaker[AsyncSession],
    message_id: uuid.UUID,
    *,
    blocks: list[dict[str, Any]],
    final_status: MessageStatus,
    usage: UsageStats | None,
    estimated_cost: float | None,
) -> None:
    """Persist final assistant message state inside a short-lived DB session."""
    async with session_factory() as finalize_session:
        await threads_repo.finalize_assistant_message(
            finalize_session,
            message_id,
            blocks=blocks,
            status=final_status,
            input_tokens=usage.input_tokens if usage is not None else None,
            output_tokens=usage.output_tokens if usage is not None else None,
            thinking_tokens=usage.thinking_tokens if usage is not None else None,
            estimated_cost_usd=estimated_cost,
        )


async def _persist_tool_call_status(
    session_factory: async_sessionmaker[AsyncSession],
    tool_call_id: uuid.UUID,
    *,
    status: ToolCallStatus,
    result: str | None = None,
    error_detail: str | None = None,
) -> None:
    """Update a tool call audit record inside a short-lived DB session."""
    async with session_factory() as session:
        await mcp_repo.update_tool_call(
            session,
            tool_call_id,
            status=status,
            result=result,
            error_detail=error_detail,
        )


async def stream_chat_turn(
    *,
    thread_id: uuid.UUID,
    prepared: PreparedTurn,
    provider: LLMProvider,
    run_registry: RunRegistry,
    session_factory: async_sessionmaker[AsyncSession],
    sanitize_errors: bool = False,
    mcp_manager: McpManager | None = None,
    approval_registry: ApprovalRegistry | None = None,
    max_tool_iterations: int = 4,
    tool_timeout_seconds: int = 30,
    tool_result_max_chars: int = _DEFAULT_TOOL_RESULT_MAX_CHARS,
    mode: str = "chat",
    allowed_tool_names: frozenset[str] | None = None,
    auto_approve_tool_names: frozenset[str] = frozenset(),
    title_provider: LLMProvider | None = None,
    title_source_text: str | None = None,
) -> AsyncGenerator[ChatStreamItem, None]:
    """Orchestrate a streaming assistant turn with optional MCP tool calling.

    Runs a bounded loop (up to ``max_tool_iterations`` rounds) forwarding
    normalized provider events, pausing cleanly via ``ApprovalRegistry`` when
    an unapproved tool call requires user consent, accumulating token usage
    across all iterations, and always persisting final DB state (even on
    disconnect or mid-approval cancellation).
    """
    run_id = uuid.uuid4()
    cancel_event = run_registry.register(run_id)

    blocks: list[dict[str, Any]] = []
    has_thinking = False
    total_input_tokens = 0
    total_output_tokens = 0
    total_thinking_tokens = 0
    saw_usage = False
    estimated_cost: float | None = None
    final_status: MessageStatus = "complete"
    stop_reason = "completed"
    error_detail: str | None = None
    pending_tool_call_id: uuid.UUID | None = None
    active_approval_id: uuid.UUID | None = None
    finalized = False
    turn_start_mono = time.monotonic()
    ttft_ms: int | None = None
    iterations = 0
    tool_calls_count = 0
    tool_errors_count = 0
    pages_read_count = 0
    max_rounds = max(1, max_tool_iterations)
    title_task: asyncio.Task[str] | None = None
    emitted_title: str | None = None

    # Snapshot active MCP tool definitions once for the turn.
    active_tools_info = (
        mcp_manager.list_active_tools() if mcp_manager is not None else []
    )
    if allowed_tool_names is not None:
        active_tools_info = [
            t for t in active_tools_info if t.name in allowed_tool_names
        ]
    tool_info_by_qualified = {t.qualified_name: t for t in active_tools_info}
    tool_definitions = [
        ToolDefinition(
            name=t.qualified_name,
            description=t.description,
            parameters=t.input_schema,
        )
        for t in active_tools_info
    ]

    history: list[ChatTurn] = list(prepared.history)

    with logfire.span(
        "chat.turn",
        mode=mode,
        run_id=str(run_id),
        thread_id=str(thread_id),
        message_id=str(prepared.assistant_message_id),
        provider=provider.name,
        model=provider.model,
        max_tool_iterations=max_tool_iterations,
    ) as turn_span:
        try:
            # 1. Emit initial metadata immediately and start LLM auto-title in parallel.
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
            if prepared.should_auto_title:
                source_text = (
                    title_source_text
                    if title_source_text is not None
                    else (prepared.history[-1].content if prepared.history else "")
                )
                if title_provider is not None:
                    title_task = asyncio.create_task(
                        _generate_llm_title(title_provider, source_text)
                    )
                else:
                    async with session_factory() as title_session:
                        emitted_title = await threads_repo.update_auto_title(
                            title_session,
                            thread_id,
                            threads_repo.generate_auto_title(source_text),
                        )
                    if emitted_title is not None:
                        yield ChatStreamItem(
                            event="title",
                            data={"thread_id": str(thread_id), "title": emitted_title},
                        )
                        emitted_title = None

            # 1b. Deep Research: draft an LLM-generated plan and wait for approval.
            skip_tool_loop = False
            if mode == "deep_research" and approval_registry is not None:
                plan_history = list(history)
                if plan_history and plan_history[-1].role == "user":
                    plan_history[-1] = ChatTurn(
                        role="user",
                        content=f"{plan_history[-1].content}\n\n{_PLAN_APPROVAL_INSTRUCTION}",
                    )
                else:
                    plan_history.append(
                        ChatTurn(role="user", content=_PLAN_APPROVAL_INSTRUCTION)
                    )

                plan_parts: list[str] = []
                iterations += 1
                async for event in provider.stream_chat(
                    plan_history,
                    cancel_event,
                    tools=None,
                ):
                    if isinstance(event, ThinkingDeltaEvent):
                        if ttft_ms is None:
                            ttft_ms = int((time.monotonic() - turn_start_mono) * 1000)
                        has_thinking = True
                        _append_block_text(blocks, "thinking", event.text)
                        yield ChatStreamItem(
                            event="thinking_delta", data={"delta": event.text}
                        )
                    elif isinstance(event, TextDeltaEvent):
                        if ttft_ms is None:
                            ttft_ms = int((time.monotonic() - turn_start_mono) * 1000)
                        plan_parts.append(event.text)
                    elif isinstance(event, UsageEvent):
                        saw_usage = True
                        total_input_tokens += event.usage.input_tokens
                        total_output_tokens += event.usage.output_tokens
                        total_thinking_tokens += event.usage.thinking_tokens

                    if cancel_event.is_set():
                        final_status = "cancelled"
                        stop_reason = "cancelled"
                        break

                plan_text = "".join(plan_parts).strip()
                if cancel_event.is_set() or not plan_text:
                    if plan_text:
                        _append_block_text(blocks, "text", plan_text)
                    final_status = "cancelled"
                    stop_reason = "cancelled"
                    skip_tool_loop = True
                else:
                    plan_approval_id = uuid.uuid4()
                    active_approval_id = plan_approval_id
                    approval_registry.register(
                        approval_id=plan_approval_id,
                        tool_call_id=prepared.assistant_message_id,
                        mcp_server_id=None,
                        server_name="deep_research",
                        tool_name="research_plan",
                    )
                    yield ChatStreamItem(
                        event="research_plan_approval",
                        data={
                            "approval_id": str(plan_approval_id),
                            "message_id": str(prepared.assistant_message_id),
                            "plan": plan_text,
                        },
                    )
                    try:
                        with logfire.span("research.plan_approval") as plan_span:
                            plan_decision = await approval_registry.wait(
                                plan_approval_id,
                                cancel_event,
                            )
                            plan_span.set_attribute("decision", plan_decision)
                    finally:
                        approval_registry.unregister(plan_approval_id)
                        active_approval_id = None

                    yield ChatStreamItem(
                        event="research_plan_resolved",
                        data={
                            "approval_id": str(plan_approval_id),
                            "message_id": str(prepared.assistant_message_id),
                            "decision": plan_decision,
                        },
                    )

                    if plan_decision != "allow_once" or cancel_event.is_set():
                        _append_block_text(blocks, "text", plan_text)
                        final_status = "cancelled"
                        stop_reason = "cancelled"
                        skip_tool_loop = True
                    else:
                        prefix = "\n\n---\n\n" if has_thinking else ""
                        saved_plan = f"{prefix}### Approved research plan\n\n{plan_text}"
                        has_thinking = True
                        _append_block_text(blocks, "thinking", saved_plan)
                        yield ChatStreamItem(
                            event="thinking_delta",
                            data={"delta": saved_plan},
                        )
                        qualified_by_name = {t.name: t.qualified_name for t in active_tools_info}
                        search_tool_name = qualified_by_name.get("web_search", "web_search")
                        read_tool_name = qualified_by_name.get("read_webpage", "read_webpage")
                        history.append(ChatTurn(role="assistant", content=plan_text))
                        history.append(
                            ChatTurn(
                                role="user",
                                content=(
                                    "Approved. Execute your research plan thoroughly using the web tools:\n"
                                    f"Budget: you have at most {max_rounds} tool-calling rounds total.\n"
                                    f"1. Run 2-3 distinct `{search_tool_name}` queries covering different angles of the topic.\n"
                                    f"2. Call `{read_tool_name}` on 3-4 distinct URLs from DIFFERENT domains/source types "
                                    "(e.g., official/primary source, news recap, stats or expert analysis; each page returns "
                                    "up to 40,000 characters). Do NOT stop after reading just 1 page — if a URL fails to "
                                    "load, pick another.\n"
                                    "3. Once you have read multiple sources (or before your round budget runs out), deliver "
                                    "a detailed, well-grounded Markdown report with sections: Summary, Key Findings, "
                                    "Caveats / Gaps, and Sources.\n"
                                    "4. Cite claims inline as [1] and list each source on its own bullet line under Sources "
                                    "as `- [N] Title — URL`. Never invent facts or URLs."
                                ),
                            )
                        )

            # 2. Bounded agentic tool-calling loop.
            for iteration in range(0 if skip_tool_loop else max_rounds):
                iterations += 1
                iteration_tool_calls: list[ToolCallRequest] = []
                iteration_text_parts: list[str] = []

                async for event in provider.stream_chat(
                    history,
                    cancel_event,
                    tools=tool_definitions or None,
                ):
                    if isinstance(event, ThinkingDeltaEvent):
                        if ttft_ms is None:
                            ttft_ms = int((time.monotonic() - turn_start_mono) * 1000)
                        has_thinking = True
                        _append_block_text(blocks, "thinking", event.text)
                        yield ChatStreamItem(
                            event="thinking_delta", data={"delta": event.text}
                        )
                    elif isinstance(event, TextDeltaEvent):
                        if ttft_ms is None:
                            ttft_ms = int((time.monotonic() - turn_start_mono) * 1000)
                        _append_block_text(blocks, "text", event.text)
                        iteration_text_parts.append(event.text)
                        yield ChatStreamItem(
                            event="text_delta", data={"delta": event.text}
                        )
                    elif isinstance(event, ToolCallEvent):
                        iteration_tool_calls.append(event.call)
                    elif isinstance(event, UsageEvent):
                        saw_usage = True
                        total_input_tokens += event.usage.input_tokens
                        total_output_tokens += event.usage.output_tokens
                        total_thinking_tokens += event.usage.thinking_tokens

                    if cancel_event.is_set():
                        final_status = "cancelled"
                        stop_reason = "cancelled"
                        break

                if cancel_event.is_set():
                    final_status = "cancelled"
                    stop_reason = "cancelled"
                    break

                # No tool calls requested — turn is complete.
                if not iteration_tool_calls:
                    break

                # Execute requested tool calls sequentially (predictable approval order).
                tool_results: list[ToolResultItem] = []
                for call in iteration_tool_calls:
                    if cancel_event.is_set():
                        final_status = "cancelled"
                        stop_reason = "cancelled"
                        break

                    tool_calls_count += 1
                    info = tool_info_by_qualified.get(call.name)
                    if info is None or mcp_manager is None:
                        tool_errors_count += 1
                        missing_msg = f"Tool '{call.name}' is unavailable or disconnected."
                        async with session_factory() as session:
                            tc_row = await mcp_repo.create_tool_call(
                                session,
                                message_id=prepared.assistant_message_id,
                                mcp_server_id=None,
                                server_name="unknown",
                                tool_name=call.name,
                                arguments=call.arguments,
                                status="error",
                            )
                            await mcp_repo.update_tool_call(
                                session,
                                tc_row.id,
                                status="error",
                                error_detail=missing_msg,
                            )
                        _append_tool_block(blocks, str(tc_row.id))
                        yield ChatStreamItem(
                            event="tool_call_completed",
                            data={
                                "tool_call_id": str(tc_row.id),
                                "message_id": str(prepared.assistant_message_id),
                                "status": "error",
                                "result": None,
                                "error_detail": missing_msg,
                            },
                        )
                        tool_results.append(
                            ToolResultItem(
                                call_id=call.call_id,
                                name=call.name,
                                content=missing_msg,
                                is_error=True,
                            )
                        )
                        continue

                    # Check per-turn auto-approve list or saved "Always allow" rule.
                    async with session_factory() as session:
                        auto_allowed = (
                            info.name in auto_approve_tool_names
                            or await mcp_repo.has_approval_rule(
                                session,
                                info.mcp_server_id,
                                info.name,
                            )
                        )
                        tc_row = await mcp_repo.create_tool_call(
                            session,
                            message_id=prepared.assistant_message_id,
                            mcp_server_id=info.mcp_server_id,
                            server_name=info.server_name,
                            tool_name=info.name,
                            arguments=call.arguments,
                            status="running" if auto_allowed else "pending_approval",
                        )

                    pending_tool_call_id = tc_row.id
                    decision = "always" if auto_allowed else None

                    if not auto_allowed:
                        if approval_registry is None:
                            decision = "deny"
                        else:
                            approval_id = uuid.uuid4()
                            active_approval_id = approval_id
                            approval_registry.register(
                                approval_id=approval_id,
                                tool_call_id=tc_row.id,
                                mcp_server_id=info.mcp_server_id,
                                server_name=info.server_name,
                                tool_name=info.name,
                            )
                            _append_tool_block(blocks, str(tc_row.id))
                            yield ChatStreamItem(
                                event="tool_approval_required",
                                data={
                                    "approval_id": str(approval_id),
                                    "tool_call_id": str(tc_row.id),
                                    "message_id": str(prepared.assistant_message_id),
                                    "mcp_server_id": str(info.mcp_server_id),
                                    "server_name": info.server_name,
                                    "tool_name": info.name,
                                    "arguments": call.arguments,
                                },
                            )
                            try:
                                with logfire.span(
                                    "mcp.tool_approval",
                                    server_name=info.server_name,
                                    tool_name=info.name,
                                    iteration=iteration,
                                ) as approval_span:
                                    decision = await approval_registry.wait(
                                        approval_id,
                                        cancel_event,
                                    )
                                    approval_span.set_attribute("decision", decision)
                            finally:
                                approval_registry.unregister(approval_id)
                                active_approval_id = None

                    if decision == "cancelled" or cancel_event.is_set():
                        await _persist_tool_call_status(
                            session_factory,
                            tc_row.id,
                            status="cancelled",
                        )
                        pending_tool_call_id = None
                        yield ChatStreamItem(
                            event="tool_call_completed",
                            data={
                                "tool_call_id": str(tc_row.id),
                                "message_id": str(prepared.assistant_message_id),
                                "status": "cancelled",
                                "result": None,
                                "error_detail": None,
                            },
                        )
                        final_status = "cancelled"
                        stop_reason = "cancelled"
                        break

                    if decision == "deny":
                        await _persist_tool_call_status(
                            session_factory,
                            tc_row.id,
                            status="denied",
                        )
                        pending_tool_call_id = None
                        yield ChatStreamItem(
                            event="tool_call_completed",
                            data={
                                "tool_call_id": str(tc_row.id),
                                "message_id": str(prepared.assistant_message_id),
                                "status": "denied",
                                "result": None,
                                "error_detail": None,
                            },
                        )
                        tool_results.append(
                            ToolResultItem(
                                call_id=call.call_id,
                                name=call.name,
                                content=_DENIED_TOOL_MESSAGE,
                                is_error=True,
                            )
                        )
                        continue

                    # Approved (allow_once or always): mark running and execute.
                    if not auto_allowed:
                        await _persist_tool_call_status(
                            session_factory,
                            tc_row.id,
                            status="running",
                        )
                    _append_tool_block(blocks, str(tc_row.id))
                    yield ChatStreamItem(
                        event="tool_call_started",
                        data={
                            "tool_call_id": str(tc_row.id),
                            "message_id": str(prepared.assistant_message_id),
                            "server_name": info.server_name,
                            "tool_name": info.name,
                            "arguments": call.arguments,
                        },
                    )

                    try:
                        with logfire.span(
                            "mcp.tool_call",
                            server_name=info.server_name,
                            tool_name=info.name,
                            iteration=iteration,
                        ) as tool_span:
                            try:
                                exec_result = await mcp_manager.call_tool(
                                    call.name,
                                    call.arguments,
                                    timeout_seconds=tool_timeout_seconds,
                                )
                            except McpConnectionError as exc:
                                tool_errors_count += 1
                                err_msg = (
                                    _GENERIC_ERROR_DETAIL
                                    if sanitize_errors
                                    else str(exc)
                                )
                                tool_span.set_attribute("status", "error")
                                tool_span.set_attribute("error_detail", err_msg)
                                raise
                            truncated_text = _truncate_tool_result(
                                exec_result.text, tool_result_max_chars
                            )
                            tc_status: ToolCallStatus = (
                                "error" if exec_result.is_error else "complete"
                            )
                            if exec_result.is_error:
                                tool_errors_count += 1
                            elif (
                                info.name == "read_webpage"
                                and not exec_result.text.startswith("Could not read webpage")
                            ):
                                pages_read_count += 1
                            err_text = (
                                truncated_text if exec_result.is_error else None
                            )
                            tool_span.set_attribute("status", tc_status)
                            tool_span.set_attribute(
                                "response_chars", len(exec_result.text)
                            )
                            tool_span.set_attribute(
                                "truncated",
                                len(exec_result.text) > tool_result_max_chars,
                            )
                            if err_text is not None:
                                tool_span.set_attribute(
                                    "error_detail",
                                    _GENERIC_ERROR_DETAIL
                                    if sanitize_errors
                                    else err_text,
                                )
                        out_text = None if exec_result.is_error else truncated_text
                        await _persist_tool_call_status(
                            session_factory,
                            tc_row.id,
                            status=tc_status,
                            result=out_text,
                            error_detail=err_text,
                        )
                        pending_tool_call_id = None
                        yield ChatStreamItem(
                            event="tool_call_completed",
                            data={
                                "tool_call_id": str(tc_row.id),
                                "message_id": str(prepared.assistant_message_id),
                                "status": tc_status,
                                "result": out_text,
                                "error_detail": err_text,
                            },
                        )
                        tool_results.append(
                            ToolResultItem(
                                call_id=call.call_id,
                                name=call.name,
                                content=truncated_text,
                                is_error=exec_result.is_error,
                            )
                        )
                    except McpConnectionError as exc:
                        err_msg = (
                            _GENERIC_ERROR_DETAIL if sanitize_errors else str(exc)
                        )
                        await _persist_tool_call_status(
                            session_factory,
                            tc_row.id,
                            status="error",
                            error_detail=err_msg,
                        )
                        pending_tool_call_id = None
                        yield ChatStreamItem(
                            event="tool_call_completed",
                            data={
                                "tool_call_id": str(tc_row.id),
                                "message_id": str(prepared.assistant_message_id),
                                "status": "error",
                                "result": None,
                                "error_detail": err_msg,
                            },
                        )
                        tool_results.append(
                            ToolResultItem(
                                call_id=call.call_id,
                                name=call.name,
                                content=err_msg,
                                is_error=True,
                            )
                        )

                if final_status == "cancelled":
                    break

                # Append model tool_calls turn + user tool_results turn for next round.
                history.append(
                    ChatTurn(
                        role="assistant",
                        content="".join(iteration_text_parts),
                        tool_calls=tuple(iteration_tool_calls),
                    )
                )
                rounds_used = iteration + 1
                rounds_remaining = max_rounds - rounds_used
                budget_note = ""
                if mode == "deep_research" and rounds_remaining > 0:
                    wrap_up = (
                        " Wrap up tool calls and write the final report now."
                        if rounds_remaining <= 2
                        else " Stop researching and write the final report before reaching 0."
                    )
                    budget_note = (
                        f"[Research budget: {rounds_used}/{max_rounds} rounds used, "
                        f"{rounds_remaining} remaining; {pages_read_count} webpage(s) read.{wrap_up}]"
                    )
                history.append(
                    ChatTurn(
                        role="user",
                        content=budget_note,
                        tool_results=tuple(tool_results),
                    )
                )

                # Cap consecutive tool rounds cleanly per configuration.
                if rounds_used >= max_rounds:
                    stop_reason = "max_iterations"
                    if mode == "deep_research":
                        history.append(
                            ChatTurn(
                                role="user",
                                content=(
                                    f"Tool round budget reached ({rounds_used}/{max_rounds}). "
                                    "Do not call any more tools. Write the final Markdown report now "
                                    "using only the sources gathered above, with sections: Summary, "
                                    "Key Findings, Caveats / Gaps, and Sources (`- [N] Title — URL`)."
                                ),
                            )
                        )
                        iterations += 1
                        async for event in provider.stream_chat(
                            history,
                            cancel_event,
                            tools=None,
                        ):
                            if isinstance(event, ThinkingDeltaEvent):
                                has_thinking = True
                                _append_block_text(blocks, "thinking", event.text)
                                yield ChatStreamItem(
                                    event="thinking_delta", data={"delta": event.text}
                                )
                            elif isinstance(event, TextDeltaEvent):
                                _append_block_text(blocks, "text", event.text)
                                yield ChatStreamItem(
                                    event="text_delta", data={"delta": event.text}
                                )
                            elif isinstance(event, UsageEvent):
                                saw_usage = True
                                total_input_tokens += event.usage.input_tokens
                                total_output_tokens += event.usage.output_tokens
                                total_thinking_tokens += event.usage.thinking_tokens
                            if cancel_event.is_set():
                                final_status = "cancelled"
                                stop_reason = "cancelled"
                                break
                        break

                    cap_note = (
                        f"\n\n[Stopped after reaching maximum tool call iterations "
                        f"({max_tool_iterations}).]"
                    )
                    _append_block_text(blocks, "text", cap_note)
                    yield ChatStreamItem(event="text_delta", data={"delta": cap_note})
                    break

        except asyncio.CancelledError:
            final_status = "cancelled"
            stop_reason = "cancelled"
            raise
        except ProviderError as exc:
            final_status = "error"
            stop_reason = "error"
            error_detail = _GENERIC_ERROR_DETAIL if sanitize_errors else exc.message
        except Exception as exc:
            final_status = "error"
            stop_reason = "error"
            error_detail = (
                _GENERIC_ERROR_DETAIL
                if sanitize_errors
                else (str(exc) or _GENERIC_ERROR_DETAIL)
            )
        finally:
            run_registry.unregister(run_id)
            if active_approval_id is not None and approval_registry is not None:
                approval_registry.unregister(active_approval_id)
            if pending_tool_call_id is not None:
                await asyncio.shield(
                    _persist_tool_call_status(
                        session_factory,
                        pending_tool_call_id,
                        status="cancelled",
                    )
                )

            usage: UsageStats | None = (
                UsageStats(
                    input_tokens=total_input_tokens,
                    output_tokens=total_output_tokens,
                    thinking_tokens=total_thinking_tokens,
                )
                if saw_usage
                else None
            )
            if usage is not None:
                estimated_cost = estimate_cost_usd(
                    provider.model,
                    input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens,
                    thinking_tokens=usage.thinking_tokens,
                )

            turn_span.set_attribute("stop_reason", stop_reason)
            turn_span.set_attribute("iterations", iterations)
            turn_span.set_attribute("tool_calls_count", tool_calls_count)
            turn_span.set_attribute("tool_errors_count", tool_errors_count)
            if ttft_ms is not None:
                turn_span.set_attribute("ttft_ms", ttft_ms)
            if saw_usage:
                turn_span.set_attribute("input_tokens", total_input_tokens)
                turn_span.set_attribute("output_tokens", total_output_tokens)
                turn_span.set_attribute("thinking_tokens", total_thinking_tokens)
                turn_span.set_attribute(
                    "total_tokens",
                    total_input_tokens + total_output_tokens + total_thinking_tokens,
                )
            if estimated_cost is not None:
                turn_span.set_attribute("estimated_cost_usd", estimated_cost)
            if error_detail is not None:
                turn_span.set_attribute("error_detail", error_detail)

            if title_task is not None:
                try:
                    generated_title = await asyncio.shield(title_task)
                except asyncio.CancelledError:
                    generated_title = None
                if generated_title:
                    async with session_factory() as title_session:
                        emitted_title = await threads_repo.update_auto_title(
                            title_session,
                            thread_id,
                            generated_title,
                        )

            # Shield DB finalization so abrupt client disconnects still save partial blocks.
            await asyncio.shield(
                _persist_final_message(
                    session_factory,
                    prepared.assistant_message_id,
                    blocks=blocks,
                    final_status=final_status,
                    usage=usage,
                    estimated_cost=estimated_cost,
                )
            )
            finalized = True

    # 3. Emit terminal title, usage, and completion/error events after persistence succeeds.
    if finalized:
        if emitted_title is not None:
            yield ChatStreamItem(
                event="title",
                data={"thread_id": str(thread_id), "title": emitted_title},
            )
        if saw_usage and final_status != "error":
            total_tokens = (
                total_input_tokens + total_output_tokens + total_thinking_tokens
            )
            yield ChatStreamItem(
                event="usage",
                data={
                    "input_tokens": total_input_tokens,
                    "output_tokens": total_output_tokens,
                    "thinking_tokens": total_thinking_tokens,
                    "total_tokens": total_tokens,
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
