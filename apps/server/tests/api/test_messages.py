import asyncio
import json
import uuid
from collections.abc import AsyncGenerator, Sequence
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
    UsageEvent,
    UsageStats,
)
from solace.providers.pricing import estimate_cost_usd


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
        assert assistant["content"] == "Hello from Solace"
        assert assistant["thinking"] == "Drafting reply"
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
        assert assistant["content"] == "Part 1 "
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
        assert assistant["content"] == "Partial"
