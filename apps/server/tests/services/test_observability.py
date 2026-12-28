import asyncio
import uuid
from collections.abc import AsyncGenerator, Sequence

from fastapi.testclient import TestClient
from logfire.testing import CaptureLogfire
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from solace.config import Settings
from solace.main import create_app
from solace.providers.base import (
    ChatTurn,
    LLMProvider,
    ProviderError,
    StreamEvent,
    TextDeltaEvent,
    ThinkingDeltaEvent,
    ToolCallEvent,
    ToolCallRequest,
    ToolDefinition,
    UsageEvent,
    UsageStats,
)
from solace.repositories import mcp as mcp_repo
from solace.repositories import threads as threads_repo
from solace.services.approvals import ApprovalRegistry
from solace.services.chat import stream_chat_turn
from solace.services.mcp_manager import McpToolExecutionResult, McpToolInfo
from solace.services.runs import RunRegistry


class _StubProvider(LLMProvider):
    name = "gemini"
    model = "gemini-3.1-flash-lite"

    def __init__(
        self,
        rounds: list[list[StreamEvent]],
        *,
        error: Exception | None = None,
    ) -> None:
        self._rounds = list(rounds)
        self._error = error

    async def stream_chat(
        self,
        messages: Sequence[ChatTurn],
        cancel_event: asyncio.Event,
        tools: Sequence[ToolDefinition] | None = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        events = self._rounds.pop(0) if self._rounds else []
        for event in events:
            if cancel_event.is_set():
                return
            yield event
        if self._error is not None:
            raise self._error


class _StubMcpManager:
    def __init__(self, tool: McpToolInfo, result: McpToolExecutionResult) -> None:
        self._tool = tool
        self._result = result

    def list_active_tools(self) -> list[McpToolInfo]:
        return [self._tool]

    async def call_tool(
        self,
        qualified_name: str,
        arguments: dict[str, object],
        timeout_seconds: int = 30,
    ) -> McpToolExecutionResult:
        return self._result


def _completed_spans(capfire: CaptureLogfire) -> dict[str, dict[str, object]]:
    """Return the final (completed) span attributes keyed by span name."""
    result: dict[str, dict[str, object]] = {}
    for span in capfire.exporter.exported_spans_as_dict():
        attrs = span.get("attributes") or {}
        if attrs.get("logfire.span_type") == "pending_span":
            continue
        result[str(span["name"])] = dict(attrs)
    return result


def test_fastapi_excludes_health_and_allows_repeated_create_app(
    capfire: CaptureLogfire,
) -> None:
    app1 = create_app(Settings(_env_file=None, logfire_token=None))
    app2 = create_app(Settings(_env_file=None, logfire_token=None))

    assert TestClient(app1).get("/api/health").status_code == 200
    assert TestClient(app2).get("/api/config").status_code == 200

    names = [str(span["name"]) for span in capfire.exporter.exported_spans_as_dict()]
    assert not any("/api/health" in name for name in names)
    assert any("/api/config" in name for name in names)


async def test_stream_chat_turn_emits_turn_span_with_usage(
    capfire: CaptureLogfire,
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
        content="Hello",
        model="gemini-3.1-flash-lite",
    )
    assert prepared is not None

    provider = _StubProvider(
        [
            [
                ThinkingDeltaEvent(text="Thinking..."),
                TextDeltaEvent(text="Hi there!"),
                UsageEvent(
                    usage=UsageStats(
                        input_tokens=100, output_tokens=20, thinking_tokens=10
                    )
                ),
            ]
        ]
    )

    items = [
        item
        async for item in stream_chat_turn(
            thread_id=thread.id,
            prepared=prepared,
            provider=provider,
            run_registry=RunRegistry(),
            session_factory=session_factory,
        )
    ]
    assert items[-1].event == "done"

    spans = _completed_spans(capfire)
    turn = spans["chat.turn"]
    assert turn["stop_reason"] == "completed"
    assert turn["iterations"] == 1
    assert turn["tool_calls_count"] == 0
    assert turn["tool_errors_count"] == 0
    assert isinstance(turn["ttft_ms"], int)
    assert turn["input_tokens"] == 100
    assert turn["output_tokens"] == 20
    assert turn["thinking_tokens"] == 10
    assert turn["total_tokens"] == 130
    assert turn["estimated_cost_usd"] is not None


async def test_stream_chat_turn_emits_approval_and_tool_call_spans(
    capfire: CaptureLogfire,
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    session_factory = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    server = await mcp_repo.create_server(
        db_session,
        name=f"echo-{uuid.uuid4().hex[:6]}",
        transport="stdio",
        command="python",
        args=[],
        env={},
    )
    tool = McpToolInfo(
        mcp_server_id=server.id,
        server_name=server.name,
        name="echo",
        qualified_name="mcp__echo__echo",
        description="Echo text",
        input_schema={"type": "object", "properties": {}},
    )
    mcp_manager = _StubMcpManager(
        tool=tool,
        result=McpToolExecutionResult(text="hello world", is_error=False),
    )

    thread = await threads_repo.create_thread(db_session)
    prepared = await threads_repo.prepare_message_turn(
        db_session,
        thread.id,
        content="Call echo",
        model="gemini-3.1-flash-lite",
    )
    assert prepared is not None

    provider = _StubProvider(
        [
            [
                ToolCallEvent(
                    call=ToolCallRequest(
                        call_id="call-1",
                        name="mcp__echo__echo",
                        arguments={"text": "hello world"},
                    )
                )
            ],
            [TextDeltaEvent(text="Done")],
        ]
    )
    approvals = ApprovalRegistry()

    async for item in stream_chat_turn(
        thread_id=thread.id,
        prepared=prepared,
        provider=provider,
        run_registry=RunRegistry(),
        session_factory=session_factory,
        mcp_manager=mcp_manager,  # type: ignore[arg-type]
        approval_registry=approvals,
    ):
        if item.event == "tool_approval_required":
            approval_id = uuid.UUID(item.data["approval_id"])
            approvals.resolve(approval_id, "allow_once")

    spans = _completed_spans(capfire)
    assert spans["mcp.tool_approval"]["decision"] == "allow_once"
    assert spans["mcp.tool_approval"]["tool_name"] == "echo"

    tool_span = spans["mcp.tool_call"]
    assert tool_span["status"] == "complete"
    assert tool_span["tool_name"] == "echo"
    assert tool_span["response_chars"] == len("hello world")
    assert tool_span["truncated"] is False

    turn = spans["chat.turn"]
    assert turn["stop_reason"] == "completed"
    assert turn["iterations"] == 2
    assert turn["tool_calls_count"] == 1
    assert turn["tool_errors_count"] == 0


async def test_stream_chat_turn_sanitizes_error_detail_on_turn_span(
    capfire: CaptureLogfire,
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
        content="Boom",
        model="gemini-3.1-flash-lite",
    )
    assert prepared is not None

    provider = _StubProvider([], error=ProviderError("secret upstream error"))
    items = [
        item
        async for item in stream_chat_turn(
            thread_id=thread.id,
            prepared=prepared,
            provider=provider,
            run_registry=RunRegistry(),
            session_factory=session_factory,
            sanitize_errors=True,
        )
    ]
    assert items[-1].event == "error"

    turn = _completed_spans(capfire)["chat.turn"]
    assert turn["stop_reason"] == "error"
    assert turn["error_detail"] == "Failed to generate response"
