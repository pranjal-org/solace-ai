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
from solace.services.approvals import ApprovalRegistry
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
        self.calls: list[str] = []

    def list_active_tools(self) -> list[McpToolInfo]:
        return list(self._tools)

    async def call_tool(
        self,
        qualified_name: str,
        arguments: dict[str, object],
        timeout_seconds: int = 30,
    ) -> McpToolExecutionResult:
        self.calls.append(qualified_name)
        if qualified_name.endswith("web_search"):
            return McpToolExecutionResult(
                text="1. **Docs**\nURL: https://example.com", is_error=False
            )
        return McpToolExecutionResult(text="Full page content.", is_error=False)


async def _make_research_fixture(
    db_session: AsyncSession,
    query: str = "Compare FastAPI vs Litestar",
):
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
        description="Unrelated tool",
        input_schema={"type": "object", "properties": {}},
    )
    prompt = _build_deep_research_prompt(query)
    thread = await threads_repo.create_thread(db_session)
    prepared = await threads_repo.prepare_message_turn(
        db_session,
        thread.id,
        content=prompt,
        model="gemini-3.1-flash-lite",
    )
    assert prepared is not None
    return thread, prepared, prompt, [search_tool, read_tool, other_tool]


async def test_deep_research_plan_approved_runs_loop_and_sums_tokens(
    capfire: CaptureLogfire,
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    session_factory = async_sessionmaker(
        bind=test_engine, class_=AsyncSession, expire_on_commit=False
    )
    thread, prepared, prompt, tools = await _make_research_fixture(db_session)
    approvals = ApprovalRegistry()
    mcp_manager = _StubMcpManager(tools)

    provider = _StubProvider(
        [
            # Call 1: plan (no tools)
            [
                TextDeltaEvent(text="**Plan:**\n1. Search FastAPI vs Litestar"),
                UsageEvent(usage=UsageStats(input_tokens=50, output_tokens=15)),
            ],
            # Call 2: web_search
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
            # Call 3: read_webpage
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
            # Call 4: final report
            [
                TextDeltaEvent(text="## Summary\nComparison report [1]."),
                UsageEvent(usage=UsageStats(input_tokens=400, output_tokens=60)),
            ],
        ]
    )

    items = []
    async for item in stream_chat_turn(
        thread_id=thread.id,
        prepared=prepared,
        provider=provider,
        run_registry=RunRegistry(),
        session_factory=session_factory,
        mcp_manager=mcp_manager,  # type: ignore[arg-type]
        approval_registry=approvals,
        max_tool_iterations=6,
        mode="deep_research",
        allowed_tool_names=DEEP_RESEARCH_TOOLS,
        auto_approve_tool_names=DEEP_RESEARCH_TOOLS,
    ):
        items.append(item)
        if item.event == "research_plan_approval":
            assert "Plan:" in item.data["plan"]
            approvals.resolve(uuid.UUID(item.data["approval_id"]), "allow_once")

    # Planning call had no tools; loop only exposed web_search & read_webpage.
    assert provider.seen_tool_names[0] == []
    assert set(provider.seen_tool_names[1]) == {
        "mcp__web__web_search",
        "mcp__web__read_webpage",
    }
    assert any(i.event == "research_plan_resolved" and i.data["decision"] == "allow_once" for i in items)
    assert not any(i.event == "tool_approval_required" for i in items)
    assert items[-1].event == "done"
    assert items[-1].data["status"] == "complete"
    assert mcp_manager.calls == ["mcp__web__web_search", "mcp__web__read_webpage"]

    messages = await threads_repo.list_thread_messages(db_session, thread.id)
    assert messages is not None
    assert messages.items[0].blocks == [{"type": "text", "text": prompt}]
    assistant_blocks = messages.items[1].blocks
    assert [b["type"] for b in assistant_blocks] == [
        "thinking",
        "tool_call",
        "tool_call",
        "text",
    ]
    assert "Approved research plan" in assistant_blocks[0]["text"]
    assert "Search FastAPI vs Litestar" in assistant_blocks[0]["text"]
    assert assistant_blocks[3]["text"] == "## Summary\nComparison report [1]."
    assert messages.items[1].input_tokens == 750

    spans = capfire.exporter.exported_spans_as_dict()
    plan_spans = [
        s
        for s in spans
        if s["name"] == "research.plan_approval"
        and (s.get("attributes") or {}).get("logfire.span_type") != "pending_span"
    ]
    assert plan_spans[-1]["attributes"]["decision"] == "allow_once"


async def test_deep_research_plan_denied_skips_tools_and_keeps_plan(
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    session_factory = async_sessionmaker(
        bind=test_engine, class_=AsyncSession, expire_on_commit=False
    )
    thread, prepared, _prompt, tools = await _make_research_fixture(db_session)
    approvals = ApprovalRegistry()
    mcp_manager = _StubMcpManager(tools)

    provider = _StubProvider(
        [
            [
                TextDeltaEvent(text="**Plan:**\n1. Search cricket highlights"),
                UsageEvent(usage=UsageStats(input_tokens=40, output_tokens=10)),
            ]
        ]
    )

    items = []
    async for item in stream_chat_turn(
        thread_id=thread.id,
        prepared=prepared,
        provider=provider,
        run_registry=RunRegistry(),
        session_factory=session_factory,
        mcp_manager=mcp_manager,  # type: ignore[arg-type]
        approval_registry=approvals,
        max_tool_iterations=6,
        mode="deep_research",
        allowed_tool_names=DEEP_RESEARCH_TOOLS,
        auto_approve_tool_names=DEEP_RESEARCH_TOOLS,
    ):
        items.append(item)
        if item.event == "research_plan_approval":
            approvals.resolve(uuid.UUID(item.data["approval_id"]), "deny")

    assert mcp_manager.calls == []
    assert any(i.event == "research_plan_resolved" and i.data["decision"] == "deny" for i in items)
    assert items[-1].event == "done"
    assert items[-1].data["status"] == "cancelled"

    messages = await threads_repo.list_thread_messages(db_session, thread.id)
    assert messages is not None
    assert messages.items[1].status == "cancelled"
    assert "Search cricket highlights" in messages.items[1].blocks[0]["text"]


async def test_deep_research_plan_cancelled_mid_approval(
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    session_factory = async_sessionmaker(
        bind=test_engine, class_=AsyncSession, expire_on_commit=False
    )
    thread, prepared, _prompt, tools = await _make_research_fixture(db_session)
    approvals = ApprovalRegistry()
    runs = RunRegistry()
    mcp_manager = _StubMcpManager(tools)

    provider = _StubProvider(
        [[TextDeltaEvent(text="**Plan:**\n1. Wait for cancel")]]
    )

    run_id = None
    items = []
    async for item in stream_chat_turn(
        thread_id=thread.id,
        prepared=prepared,
        provider=provider,
        run_registry=runs,
        session_factory=session_factory,
        mcp_manager=mcp_manager,  # type: ignore[arg-type]
        approval_registry=approvals,
        max_tool_iterations=6,
        mode="deep_research",
        allowed_tool_names=DEEP_RESEARCH_TOOLS,
        auto_approve_tool_names=DEEP_RESEARCH_TOOLS,
    ):
        items.append(item)
        if item.event == "meta":
            run_id = uuid.UUID(item.data["run_id"])
        elif item.event == "research_plan_approval" and run_id is not None:
            runs.cancel(run_id)

    assert mcp_manager.calls == []
    assert items[-1].event == "done"
    assert items[-1].data["status"] == "cancelled"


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


def test_deep_research_routes_to_openrouter_and_free_pricing_is_zero() -> None:
    from types import SimpleNamespace

    from solace.api.threads import (
        GEMINI_OPENAI_BASE_URL,
        OPENROUTER_BASE_URL,
        get_llm_provider,
    )
    from solace.providers.openai_compat import OpenAICompatibleProvider
    from solace.providers.pricing import estimate_cost_usd
    from solace.schemas.threads import MessageCreateRequest

    settings = Settings(
        _env_file=None,
        gemini_api_key="gem-key",
        gemini_model="gemini-3.1-flash-lite",
        openrouter_api_key="or-key",
        openrouter_model="z-ai/glm-5.3:free",
    )
    fake_http_request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(settings=settings)))

    chat_provider = get_llm_provider(
        MessageCreateRequest(content="Hello", mode="chat"),
        fake_http_request,  # type: ignore[arg-type]
    )
    assert isinstance(chat_provider, OpenAICompatibleProvider)
    assert chat_provider.name == "gemini"
    assert chat_provider.model == "gemini-3.1-flash-lite"
    assert chat_provider._endpoint == f"{GEMINI_OPENAI_BASE_URL.rstrip('/')}/chat/completions"

    research_provider = get_llm_provider(
        MessageCreateRequest(content="Deep topic", mode="deep_research"),
        fake_http_request,  # type: ignore[arg-type]
    )
    assert isinstance(research_provider, OpenAICompatibleProvider)
    assert research_provider.name == "openrouter"
    assert research_provider.model == "z-ai/glm-5.3:free"
    assert research_provider._endpoint == f"{OPENROUTER_BASE_URL}/chat/completions"

    # OpenRouter-only config (no GEMINI_API_KEY) still allows Deep Research.
    or_only_settings = Settings(
        _env_file=None,
        gemini_api_key=None,
        openrouter_api_key="or-key",
        openrouter_model="z-ai/glm-5.3:free",
    )
    or_only_request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(settings=or_only_settings))
    )
    assert (
        get_llm_provider(
            MessageCreateRequest(content="Deep topic", mode="deep_research"),
            or_only_request,  # type: ignore[arg-type]
        ).name
        == "openrouter"
    )

    assert estimate_cost_usd("z-ai/glm-5.3:free", input_tokens=1000, output_tokens=500) == 0.0


async def test_deep_research_sends_budget_notes_and_forces_final_synthesis(
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    session_factory = async_sessionmaker(
        bind=test_engine, class_=AsyncSession, expire_on_commit=False
    )
    thread, prepared, _prompt, tools = await _make_research_fixture(db_session)
    approvals = ApprovalRegistry()
    mcp_manager = _StubMcpManager(tools)

    provider = _StubProvider(
        [
            # Plan call
            [TextDeltaEvent(text="**Plan:**\n1. Search and read")],
            # Round 1: web_search
            [
                ToolCallEvent(
                    call=ToolCallRequest(
                        call_id="c1",
                        name="mcp__web__web_search",
                        arguments={"query": "fastapi"},
                    )
                )
            ],
            # Round 2 (hits cap=2): read_webpage
            [
                ToolCallEvent(
                    call=ToolCallRequest(
                        call_id="c2",
                        name="mcp__web__read_webpage",
                        arguments={"url": "https://example.com"},
                    )
                )
            ],
            # Forced final synthesis call (tools=None)
            [TextDeltaEvent(text="## Summary\nFinal synthesized report.")],
        ]
    )

    items = []
    async for item in stream_chat_turn(
        thread_id=thread.id,
        prepared=prepared,
        provider=provider,
        run_registry=RunRegistry(),
        session_factory=session_factory,
        mcp_manager=mcp_manager,  # type: ignore[arg-type]
        approval_registry=approvals,
        max_tool_iterations=2,
        mode="deep_research",
        allowed_tool_names=DEEP_RESEARCH_TOOLS,
        auto_approve_tool_names=DEEP_RESEARCH_TOOLS,
    ):
        items.append(item)
        if item.event == "research_plan_approval":
            approvals.resolve(uuid.UUID(item.data["approval_id"]), "allow_once")

    # Upfront budget stated in post-approval prompt.
    assert "at most 2 tool-calling rounds total" in provider.seen_histories[1][-1].content
    # Live budget counter attached after round 1.
    assert "1/2 rounds used, 1 remaining" in provider.seen_histories[2][-1].content
    assert "Wrap up tool calls" in provider.seen_histories[2][-1].content
    # Forced synthesis call ran with tools=None and produced final report.
    assert provider.seen_tool_names[3] == []
    assert "Tool round budget reached (2/2)" in provider.seen_histories[3][-1].content

    messages = await threads_repo.list_thread_messages(db_session, thread.id)
    assert messages is not None
    assert messages.items[1].blocks[-1] == {
        "type": "text",
        "text": "## Summary\nFinal synthesized report.",
    }
    assert "Stopped after reaching maximum" not in str(messages.items[1].blocks)


async def test_stream_chat_turn_generates_llm_title_from_raw_prompt(
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    session_factory = async_sessionmaker(
        bind=test_engine, class_=AsyncSession, expire_on_commit=False
    )
    thread = await threads_repo.create_thread(db_session)
    prepared = await threads_repo.prepare_message_turn(
        db_session,
        thread.id,
        content="Give me deep analysis on IPL 2027 auction.\n[Deep Research — Current date: 2026-12-30]",
        model="gemini-3.1-flash-lite",
    )
    assert prepared is not None

    main_provider = _StubProvider([[TextDeltaEvent(text="Done")]])
    title_provider = _StubProvider([[TextDeltaEvent(text='"IPL 2027 Auction Analysis."')]])

    items = [
        item
        async for item in stream_chat_turn(
            thread_id=thread.id,
            prepared=prepared,
            provider=main_provider,
            run_registry=RunRegistry(),
            session_factory=session_factory,
            title_provider=title_provider,
            title_source_text="Give me deep analysis on IPL 2027 auction.",
        )
    ]

    title_events = [i for i in items if i.event == "title"]
    assert len(title_events) == 1
    assert title_events[0].data["title"] == "IPL 2027 Auction Analysis"
    assert "[Deep Research" not in title_provider.seen_histories[0][0].content

    updated = await threads_repo.get_thread(db_session, thread.id)
    assert updated is not None
    assert updated.title == "IPL 2027 Auction Analysis"

