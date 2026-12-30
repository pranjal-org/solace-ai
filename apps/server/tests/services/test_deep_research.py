import asyncio
import uuid
from collections.abc import AsyncGenerator, Sequence

from httpx import AsyncClient
from logfire.testing import CaptureLogfire
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from solace.api.threads import DEEP_RESEARCH_TOOLS, _build_deep_research_prompt
from solace.config import Settings
from solace.providers.base import (
    ChatTurn,
    LLMProvider,
    StreamEvent,
    TextDeltaEvent,
    ToolCallEvent,
    ToolCallRequest,
    ToolDefinition,
    UsageEvent,
    UsageStats,
)
from solace.repositories import mcp as mcp_repo
from solace.repositories import threads as threads_repo
from solace.services.chat import stream_chat_turn
from solace.services.mcp_manager import McpToolExecutionResult, McpToolInfo
from solace.services.runs import RunRegistry


class _StubProvider(LLMProvider):
    name = "gemini"
    model = "gemini-3.1-flash-lite"

    def __init__(self, rounds: list[list[StreamEvent]]) -> None:
        self._rounds = list(rounds)
        self.seen_tool_names: list[list[str]] = []
        self.seen_histories: list[list[ChatTurn]] = []
        self._idx = 0

    async def stream_chat(
        self,
        messages: Sequence[ChatTurn],
        cancel_event: asyncio.Event,
        tools: Sequence[ToolDefinition] | None = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        self.seen_histories.append(list(messages))
        self.seen_tool_names.append([t.name for t in (tools or [])])
        events = self._rounds[self._idx] if self._idx < len(self._rounds) else []
        self._idx += 1
        for event in events:
            if cancel_event.is_set():
                return
            yield event


class _StubMcpManager:
    def __init__(self, tools: list[McpToolInfo]) -> None:
        self._tools = tools

    def list_active_tools(self) -> list[McpToolInfo]:
        return list(self._tools)

    async def call_tool(
        self,
        qualified_name: str,
        arguments: dict[str, object],
        timeout_seconds: int = 30,
    ) -> McpToolExecutionResult:
        if qualified_name.endswith("web_search"):
            return McpToolExecutionResult(text="1. **Docs**\nURL: https://example.com", is_error=False)
        return McpToolExecutionResult(text="Full page content.", is_error=False)


async def test_deep_research_free_form_loop_filters_and_auto_approves(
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
        name=f"web-{uuid.uuid4().hex[:6]}",
        transport="streamable_http",
        url="http://127.0.0.1:8100/mcp",
    )
    search_tool = McpToolInfo(
        mcp_server_id=server.id,
        server_name=server.name,
        name="web_search",
        qualified_name="mcp__web__web_search",
        description="Search",
        input_schema={"type": "object", "properties": {}},
    )
    read_tool = McpToolInfo(
        mcp_server_id=server.id,
        server_name=server.name,
        name="read_webpage",
        qualified_name="mcp__web__read_webpage",
        description="Read",
        input_schema={"type": "object", "properties": {}},
    )
    other_tool = McpToolInfo(
        mcp_server_id=server.id,
        server_name=server.name,
        name="delete_repo",
        qualified_name="mcp__github__delete_repo",
        description="Dangerous unrelated tool",
        input_schema={"type": "object", "properties": {}},
    )

    prompt = _build_deep_research_prompt("Compare FastAPI vs Litestar")
    assert prompt.startswith("Compare FastAPI vs Litestar")
    thread = await threads_repo.create_thread(db_session)
    prepared = await threads_repo.prepare_message_turn(
        db_session,
        thread.id,
        content=prompt,
        model="gemini-3.1-flash-lite",
    )
    assert prepared is not None

    provider = _StubProvider(
        [
            [
                ToolCallEvent(
                    call=ToolCallRequest(
                        call_id="c1",
                        name="mcp__web__web_search",
                        arguments={"query": "fastapi vs litestar"},
                    )
                ),
                UsageEvent(usage=UsageStats(input_tokens=100, output_tokens=20)),
            ],
            [
                ToolCallEvent(
                    call=ToolCallRequest(
                        call_id="c2",
                        name="mcp__web__read_webpage",
                        arguments={"url": "https://example.com"},
                    )
                ),
                UsageEvent(usage=UsageStats(input_tokens=200, output_tokens=20)),
            ],
            [
                TextDeltaEvent(text="## Summary\nComparison report [1]."),
                UsageEvent(usage=UsageStats(input_tokens=400, output_tokens=60)),
            ],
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
            mcp_manager=_StubMcpManager([search_tool, read_tool, other_tool]),  # type: ignore[arg-type]
            max_tool_iterations=6,
            mode="deep_research",
            allowed_tool_names=DEEP_RESEARCH_TOOLS,
            auto_approve_tool_names=DEEP_RESEARCH_TOOLS,
        )
    ]

    # Only web_search & read_webpage were exposed; unrelated tools were hidden.
    assert set(provider.seen_tool_names[0]) == {
        "mcp__web__web_search",
        "mcp__web__read_webpage",
    }
    # No approval prompts emitted for Deep Research web tools.
    assert not any(i.event == "tool_approval_required" for i in items)
    assert items[-1].event == "done"
    assert items[-1].data["status"] == "complete"

    # Saved user message matches exactly what Gemini received.
    assert provider.seen_histories[0][-1].content == prompt
    messages = await threads_repo.list_thread_messages(db_session, thread.id)
    assert messages is not None
    assert messages.items[0].content == prompt
    assert messages.items[1].content == "## Summary\nComparison report [1]."
    assert messages.items[1].input_tokens == 700

    turn_spans = [
        s
        for s in capfire.exporter.exported_spans_as_dict()
        if s["name"] == "chat.turn"
        and (s.get("attributes") or {}).get("logfire.span_type") != "pending_span"
    ]
    assert turn_spans[-1]["attributes"]["mode"] == "deep_research"
    assert turn_spans[-1]["attributes"]["iterations"] == 3


async def test_deep_research_returns_409_when_web_tools_missing(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    app = async_client._transport.app  # type: ignore[attr-defined]
    app.state.settings = Settings(
        _env_file=None,
        gemini_api_key="test-key",
        gemini_model="gemini-3.1-flash-lite",
    )

    created = await async_client.post("/api/threads", json={})
    assert created.status_code == 201
    thread_id = created.json()["id"]

    res = await async_client.post(
        f"/api/threads/{thread_id}/messages",
        json={"content": "Research topic", "mode": "deep_research"},
    )
    assert res.status_code == 409
    assert "Web Search" in res.json()["detail"]

    messages = await threads_repo.list_thread_messages(
        db_session, uuid.UUID(thread_id)
    )
    assert messages is not None
    assert messages.items == []
