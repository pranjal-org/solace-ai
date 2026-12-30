import asyncio
import json
import sys
import uuid
from collections.abc import AsyncGenerator, Sequence
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from solace.api.threads import get_llm_provider
from solace.config import Settings
from solace.db.session import get_db_session, get_db_session_factory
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
from solace.providers.pricing import estimate_cost_usd
from solace.repositories import mcp as mcp_repo

FIXTURE_SERVER = Path(__file__).resolve().parents[1] / "fixtures" / "echo_mcp_server.py"


class _FakeProvider(LLMProvider):
    name = "fake"

    def __init__(
        self,
        events: list[StreamEvent],
        *,
        model: str = "gemini-3.1-flash-lite",
        error: Exception | None = None,
        delay_seconds: float = 0.0,
    ) -> None:
        self.model = model
        self._events = events
        self._error = error
        self._delay_seconds = delay_seconds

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
            if self._delay_seconds > 0:
                await asyncio.sleep(self._delay_seconds)
            if cancel_event.is_set():
                return
        if self._error is not None:
            raise self._error


def _parse_sse(raw: str) -> list[tuple[str, dict[str, Any]]]:
    frames: list[tuple[str, dict[str, Any]]] = []
    for block in raw.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = ""
        data_raw = ""
        for line in block.splitlines():
            if line.startswith("event: "):
                event_name = line.removeprefix("event: ").strip()
            elif line.startswith("data: "):
                data_raw = line.removeprefix("data: ").strip()
        frames.append((event_name, json.loads(data_raw)))
    return frames


def _build_app(
    test_engine: AsyncEngine,
    provider: LLMProvider | None = None,
    *,
    settings: Settings | None = None,
) -> Any:
    app = create_app(settings or Settings(_env_file=None))
    session_factory = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async def _override_get_db_session() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = _override_get_db_session
    app.dependency_overrides[get_db_session_factory] = lambda: session_factory
    if provider is not None:
        app.dependency_overrides[get_llm_provider] = lambda: provider
    return app


async def test_stream_message_happy_path_persists_thinking_usage_and_title(
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    provider = _FakeProvider(
        [
            ThinkingDeltaEvent(text="Drafting reply"),
            TextDeltaEvent(text="Hello "),
            TextDeltaEvent(text="from Solace"),
            UsageEvent(
                usage=UsageStats(input_tokens=100, output_tokens=20, thinking_tokens=10)
            ),
        ]
    )
    app = _build_app(test_engine, provider)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        thread = (await client.post("/api/threads", json={})).json()
        thread_id = thread["id"]

        res = await client.post(
            f"/api/threads/{thread_id}/messages",
            json={"content": "  Say hello to me!  "},
        )
        assert res.status_code == 200
        assert res.headers["content-type"].startswith("text/event-stream")
        assert res.headers["x-accel-buffering"] == "no"

        frames = _parse_sse(res.text)
        assert [name for name, _ in frames] == [
            "meta",
            "title",
            "thinking_delta",
            "text_delta",
            "text_delta",
            "usage",
            "done",
        ]
        assert frames[1][1]["title"] == "Say hello to me"
        assert frames[-1][1]["status"] == "complete"

        expected_cost = estimate_cost_usd(
            "gemini-3.1-flash-lite",
            input_tokens=100,
            output_tokens=20,
            thinking_tokens=10,
        )
        assert frames[5][1]["estimated_cost_usd"] == pytest.approx(expected_cost)

        # Confirm persistence via GET messages and GET usage.
        messages = (await client.get(f"/api/threads/{thread_id}/messages")).json()
        assert messages["total"] == 2
        assistant = messages["items"][1]
        assert assistant["role"] == "assistant"
        assert assistant["blocks"] == [
            {"type": "thinking", "text": "Drafting reply"},
            {"type": "text", "text": "Hello from Solace"},
        ]
        assert assistant["status"] == "complete"
        assert assistant["model"] == "gemini-3.1-flash-lite"

        usage = (await client.get(f"/api/threads/{thread_id}/usage")).json()
        assert usage == {
            "thread_id": thread_id,
            "input_tokens": 100,
            "output_tokens": 20,
            "thinking_tokens": 10,
            "total_tokens": 130,
            "estimated_cost_usd": pytest.approx(expected_cost),
            "unpriced_messages": 0,
        }


async def test_stream_message_missing_api_key_returns_503_without_writing_rows(
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    app = _build_app(
        test_engine,
        provider=None,
        settings=Settings(_env_file=None, gemini_api_key=None),
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        thread_id = (await client.post("/api/threads", json={})).json()["id"]
        res = await client.post(
            f"/api/threads/{thread_id}/messages",
            json={"content": "Hello"},
        )
        assert res.status_code == 503

        messages = (await client.get(f"/api/threads/{thread_id}/messages")).json()
        assert messages["total"] == 0


async def test_stream_message_validation_and_not_found(
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    app = _build_app(test_engine, _FakeProvider([]))
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        missing_id = str(uuid.uuid4())
        assert (
            await client.post(
                f"/api/threads/{missing_id}/messages", json={"content": "Hi"}
            )
        ).status_code == 404
        assert (
            await client.get(f"/api/threads/{missing_id}/usage")
        ).status_code == 404
        assert (
            await client.post(f"/api/runs/{missing_id}/cancel")
        ).status_code == 404

        thread_id = (await client.post("/api/threads", json={})).json()["id"]
        assert (
            await client.post(
                f"/api/threads/{thread_id}/messages", json={"content": "   "}
            )
        ).status_code == 422
        assert (
            await client.post(
                f"/api/threads/{thread_id}/messages", json={"content": "a" * 5001}
            )
        ).status_code == 422


async def test_stream_message_mid_stream_cancel_preserves_partial_text(
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    first_chunk_emitted = asyncio.Event()
    release_after_cancel = asyncio.Event()

    class _GatedProvider(LLMProvider):
        name = "fake"
        model = "gemini-3.1-flash-lite"

        async def stream_chat(
            self,
            messages: Sequence[ChatTurn],
            cancel_event: asyncio.Event,
            tools: Sequence[ToolDefinition] | None = None,
        ) -> AsyncGenerator[StreamEvent, None]:
            yield TextDeltaEvent(text="Part 1 ")
            first_chunk_emitted.set()
            await release_after_cancel.wait()
            if cancel_event.is_set():
                return
            yield TextDeltaEvent(text="Part 2 ")
            yield TextDeltaEvent(text="Part 3")

    app = _build_app(test_engine, _GatedProvider())
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        thread_id = (await client.post("/api/threads", json={})).json()["id"]

        stream_task = asyncio.create_task(
            client.post(
                f"/api/threads/{thread_id}/messages",
                json={"content": "Write a long answer"},
            )
        )

        # Wait until the provider has emitted "Part 1 " and is paused mid-stream.
        await asyncio.wait_for(first_chunk_emitted.wait(), timeout=2.0)

        active_run_ids = list(app.state.run_registry._events.keys())
        assert len(active_run_ids) == 1
        run_id = str(active_run_ids[0])

        cancel_res = await client.post(f"/api/runs/{run_id}/cancel")
        assert cancel_res.status_code == 200
        assert cancel_res.json() == {
            "run_id": run_id,
            "status": "cancelling",
        }

        release_after_cancel.set()
        res = await stream_task
        assert res.status_code == 200
        frames = _parse_sse(res.text)
        assert frames[0][1]["run_id"] == run_id
        assert frames[-1][0] == "done"
        assert frames[-1][1]["status"] == "cancelled"

        messages = (await client.get(f"/api/threads/{thread_id}/messages")).json()
        assistant = messages["items"][1]
        assert assistant["status"] == "cancelled"
        assert assistant["blocks"] == [{"type": "text", "text": "Part 1 "}]
        assert assistant["estimated_cost_usd"] is None

        usage = (await client.get(f"/api/threads/{thread_id}/usage")).json()
        assert usage["unpriced_messages"] == 1


async def test_stream_message_hosted_error_is_sanitized(
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    provider = _FakeProvider(
        [TextDeltaEvent(text="Partial")],
        error=ProviderError("secret upstream token 12345"),
    )
    app = _build_app(
        test_engine,
        provider,
        settings=Settings(_env_file=None, runtime_mode="hosted"),
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        thread_id = (await client.post("/api/threads", json={})).json()["id"]
        res = await client.post(
            f"/api/threads/{thread_id}/messages",
            json={"content": "Trigger failure"},
        )
        assert res.status_code == 200
        frames = _parse_sse(res.text)
        assert frames[-1][0] == "error"
        assert frames[-1][1]["detail"] == "Failed to generate response"
        assert "secret upstream token" not in res.text

        messages = (await client.get(f"/api/threads/{thread_id}/messages")).json()
        assistant = messages["items"][1]
        assert assistant["status"] == "error"
        assert assistant["blocks"] == [{"type": "text", "text": "Partial"}]


class _ScriptedToolProvider(LLMProvider):
    """Provider returning scripted turns across tool-loop iterations."""

    name = "scripted"
    model = "gemini-3.1-flash-lite"

    def __init__(self, turns: list[list[StreamEvent]]) -> None:
        self._turns = turns
        self.call_count = 0
        self.seen_histories: list[list[ChatTurn]] = []

    async def stream_chat(
        self,
        messages: Sequence[ChatTurn],
        cancel_event: asyncio.Event,
        tools: Sequence[ToolDefinition] | None = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        self.seen_histories.append(list(messages))
        idx = min(self.call_count, len(self._turns) - 1)
        self.call_count += 1
        for event in self._turns[idx]:
            if cancel_event.is_set():
                return
            yield event


async def _connect_echo_server(app: Any, session: AsyncSession) -> str:
    server = await mcp_repo.create_server(
        session,
        name="Echo Test",
        transport="stdio",
        command=sys.executable,
        args=[str(FIXTURE_SERVER)],
        env={"ECHO_PREFIX": "ok:"},
    )
    await app.state.mcp_manager.connect_server(server)
    return str(server.id)


async def test_unknown_approval_returns_404(
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    app = _build_app(test_engine, _FakeProvider([]))
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            f"/api/approvals/{uuid.uuid4()}",
            json={"decision": "allow_once"},
        )
        assert res.status_code == 404


async def test_tool_loop_allow_once_executes_real_mcp_and_sums_usage(
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    provider = _ScriptedToolProvider(
        [
            [
                ToolCallEvent(
                    call=ToolCallRequest(
                        call_id="c1",
                        name="mcp__echo_test__echo",
                        arguments={"text": "ping"},
                        thought_signature="sig-1",
                    )
                ),
                UsageEvent(usage=UsageStats(input_tokens=50, output_tokens=10)),
            ],
            [
                TextDeltaEvent(text="Echo returned ok:ping"),
                UsageEvent(usage=UsageStats(input_tokens=80, output_tokens=15)),
            ],
        ]
    )
    app = _build_app(test_engine, provider)
    try:
        await _connect_echo_server(app, db_session)
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            thread_id = (await client.post("/api/threads", json={})).json()["id"]

            stream_task = asyncio.create_task(
                client.post(
                    f"/api/threads/{thread_id}/messages",
                    json={"content": "Use echo tool"},
                )
            )

            # Wait until approval prompt is registered.
            for _ in range(100):
                if app.state.approval_registry._pending:
                    break
                await asyncio.sleep(0.01)
            approval_ids = list(app.state.approval_registry._pending.keys())
            assert len(approval_ids) == 1
            approval_id = str(approval_ids[0])

            approve_res = await client.post(
                f"/api/approvals/{approval_id}",
                json={"decision": "allow_once"},
            )
            assert approve_res.status_code == 200
            assert approve_res.json()["decision"] == "allow_once"

            res = await stream_task
            assert res.status_code == 200
            frames = _parse_sse(res.text)
            event_names = [name for name, _ in frames]
            assert "tool_approval_required" in event_names
            assert "tool_call_started" in event_names
            assert "tool_call_completed" in event_names
            assert event_names[-1] == "done"

            completed_data = next(
                data for name, data in frames if name == "tool_call_completed"
            )
            assert completed_data["status"] == "complete"
            assert completed_data["result"] == "ok:ping"

            usage_data = next(data for name, data in frames if name == "usage")
            assert usage_data["input_tokens"] == 130
            assert usage_data["output_tokens"] == 25
            assert usage_data["total_tokens"] == 155

            # Second provider call received model function_call + tool_result turns.
            second_history = provider.seen_histories[1]
            assert second_history[-2].tool_calls[0].thought_signature == "sig-1"
            assert second_history[-1].tool_results[0].content == "ok:ping"

            # GET messages batch-loads persisted tool_calls.
            messages = (await client.get(f"/api/threads/{thread_id}/messages")).json()
            assistant = messages["items"][1]
            assert assistant["blocks"][-1] == {
                "type": "text",
                "text": "Echo returned ok:ping",
            }
            assert any(b["type"] == "tool_call" for b in assistant["blocks"])
            assert len(assistant["tool_calls"]) == 1
            assert assistant["tool_calls"][0]["tool_name"] == "echo"
            assert assistant["tool_calls"][0]["status"] == "complete"
            assert assistant["tool_calls"][0]["result"] == "ok:ping"
    finally:
        await app.state.mcp_manager.close_all()


async def test_tool_loop_always_rule_skips_second_prompt(
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    app = _build_app(test_engine, _FakeProvider([]))
    try:
        await _connect_echo_server(app, db_session)
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            thread_id = (await client.post("/api/threads", json={})).json()["id"]

            # Turn 1: user picks "always".
            provider_1 = _ScriptedToolProvider(
                [
                    [
                        ToolCallEvent(
                            call=ToolCallRequest(
                                call_id="c1",
                                name="mcp__echo_test__echo",
                                arguments={"text": "first"},
                            )
                        )
                    ],
                    [TextDeltaEvent(text="Done 1")],
                ]
            )
            app.dependency_overrides[get_llm_provider] = lambda: provider_1
            stream_task = asyncio.create_task(
                client.post(
                    f"/api/threads/{thread_id}/messages",
                    json={"content": "First echo"},
                )
            )
            for _ in range(100):
                if app.state.approval_registry._pending:
                    break
                await asyncio.sleep(0.01)
            approval_id = str(next(iter(app.state.approval_registry._pending.keys())))
            await client.post(
                f"/api/approvals/{approval_id}",
                json={"decision": "always"},
            )
            res_1 = await stream_task
            assert any(name == "tool_approval_required" for name, _ in _parse_sse(res_1.text))

            # Turn 2: saved rule auto-allows without prompting.
            provider_2 = _ScriptedToolProvider(
                [
                    [
                        ToolCallEvent(
                            call=ToolCallRequest(
                                call_id="c2",
                                name="mcp__echo_test__echo",
                                arguments={"text": "second"},
                            )
                        )
                    ],
                    [TextDeltaEvent(text="Done 2")],
                ]
            )
            app.dependency_overrides[get_llm_provider] = lambda: provider_2
            res_2 = await client.post(
                f"/api/threads/{thread_id}/messages",
                json={"content": "Second echo"},
            )
            frames_2 = _parse_sse(res_2.text)
            names_2 = [name for name, _ in frames_2]
            assert "tool_approval_required" not in names_2
            assert "tool_call_started" in names_2
            assert "tool_call_completed" in names_2
            completed_2 = next(
                data for name, data in frames_2 if name == "tool_call_completed"
            )
            assert completed_2["result"] == "ok:second"
    finally:
        await app.state.mcp_manager.close_all()


async def test_tool_loop_deny_and_cancel_mid_approval(
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    app = _build_app(test_engine, _FakeProvider([]))
    try:
        await _connect_echo_server(app, db_session)
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            thread_id = (await client.post("/api/threads", json={})).json()["id"]

            # 1. Deny feeds denial error back to the model cleanly.
            deny_provider = _ScriptedToolProvider(
                [
                    [
                        ToolCallEvent(
                            call=ToolCallRequest(
                                call_id="d1",
                                name="mcp__echo_test__echo",
                                arguments={"text": "blocked"},
                            )
                        )
                    ],
                    [TextDeltaEvent(text="Understood, skipped.")],
                ]
            )
            app.dependency_overrides[get_llm_provider] = lambda: deny_provider
            stream_task = asyncio.create_task(
                client.post(
                    f"/api/threads/{thread_id}/messages",
                    json={"content": "Try echo"},
                )
            )
            for _ in range(100):
                if app.state.approval_registry._pending:
                    break
                await asyncio.sleep(0.01)
            approval_id = str(next(iter(app.state.approval_registry._pending.keys())))
            await client.post(
                f"/api/approvals/{approval_id}",
                json={"decision": "deny"},
            )
            res = await stream_task
            frames = _parse_sse(res.text)
            completed = next(
                data for name, data in frames if name == "tool_call_completed"
            )
            assert completed["status"] == "denied"
            assert deny_provider.seen_histories[1][-1].tool_results[0].is_error is True

            # 2. Cancel mid-approval unblocks immediately and marks cancelled.
            cancel_provider = _ScriptedToolProvider(
                [
                    [
                        ToolCallEvent(
                            call=ToolCallRequest(
                                call_id="x1",
                                name="mcp__echo_test__echo",
                                arguments={"text": "wait"},
                            )
                        )
                    ]
                ]
            )
            app.dependency_overrides[get_llm_provider] = lambda: cancel_provider
            cancel_task = asyncio.create_task(
                client.post(
                    f"/api/threads/{thread_id}/messages",
                    json={"content": "Cancel while pending"},
                )
            )
            for _ in range(100):
                if app.state.approval_registry._pending:
                    break
                await asyncio.sleep(0.01)
            run_id = str(next(iter(app.state.run_registry._events.keys())))
            assert (await client.post(f"/api/runs/{run_id}/cancel")).status_code == 200
            cancel_res = await cancel_task
            cancel_frames = _parse_sse(cancel_res.text)
            assert cancel_frames[-1][0] == "done"
            assert cancel_frames[-1][1]["status"] == "cancelled"

            messages = (await client.get(f"/api/threads/{thread_id}/messages")).json()
            assert messages["items"][-1]["tool_calls"][0]["status"] == "cancelled"
    finally:
        await app.state.mcp_manager.close_all()


async def test_tool_loop_stops_at_max_iterations(
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    app = _build_app(
        test_engine,
        _FakeProvider([]),
        settings=Settings(_env_file=None, mcp_max_tool_iterations=4),
    )
    try:
        mcp_server_id = await _connect_echo_server(app, db_session)
        await mcp_repo.add_approval_rule(db_session, uuid.UUID(mcp_server_id), "echo")

        loop_provider = _ScriptedToolProvider(
            [
                [
                    ToolCallEvent(
                        call=ToolCallRequest(
                            call_id="loop",
                            name="mcp__echo_test__echo",
                            arguments={"text": "again"},
                        )
                    )
                ]
            ]
        )
        app.dependency_overrides[get_llm_provider] = lambda: loop_provider

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            thread_id = (await client.post("/api/threads", json={})).json()["id"]
            res = await client.post(
                f"/api/threads/{thread_id}/messages",
                json={"content": "Loop forever"},
            )
            frames = _parse_sse(res.text)
            assert loop_provider.call_count == 4
            assert frames[-1][0] == "done"
            assert frames[-1][1]["status"] == "complete"

            messages = (await client.get(f"/api/threads/{thread_id}/messages")).json()
            assistant = messages["items"][1]
            assert "maximum tool call iterations (4)" in assistant["blocks"][-1]["text"]
            assert len(assistant["tool_calls"]) == 4
    finally:
        await app.state.mcp_manager.close_all()
