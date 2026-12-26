import asyncio
from collections.abc import AsyncGenerator
from types import SimpleNamespace
from typing import Any

import pytest

from solace.providers.base import (
    ChatTurn,
    ProviderError,
    TextDeltaEvent,
    ThinkingDeltaEvent,
    UsageEvent,
)
from solace.providers.gemini import GeminiProvider


def _make_chunk(
    parts: list[Any],
    usage_metadata: Any = None,
) -> Any:
    return SimpleNamespace(
        candidates=[SimpleNamespace(content=SimpleNamespace(parts=parts))],
        usage_metadata=usage_metadata,
    )


class _FakeModels:
    def __init__(self, chunks: list[Any], error: Exception | None = None) -> None:
        self._chunks = chunks
        self._error = error
        self.last_call: dict[str, Any] | None = None

    async def generate_content_stream(
        self,
        *,
        model: str,
        contents: list[Any],
        config: Any,
    ) -> AsyncGenerator[Any, None]:
        self.last_call = {"model": model, "contents": contents, "config": config}

        async def _iter() -> AsyncGenerator[Any, None]:
            for chunk in self._chunks:
                yield chunk
            if self._error is not None:
                raise self._error

        return _iter()


class _FakeClient:
    def __init__(self, chunks: list[Any], error: Exception | None = None) -> None:
        self.models = _FakeModels(chunks, error=error)
        self.aio = SimpleNamespace(models=self.models)


async def test_gemini_provider_streams_thoughts_text_and_usage() -> None:
    chunks = [
        _make_chunk([SimpleNamespace(text="Plan step", thought=True)]),
        _make_chunk([SimpleNamespace(text="Hello ", thought=False)]),
        _make_chunk(
            [SimpleNamespace(text="world!", thought=False)],
            usage_metadata=SimpleNamespace(
                prompt_token_count=12,
                candidates_token_count=5,
                thoughts_token_count=7,
            ),
        ),
    ]
    fake_client = _FakeClient(chunks)
    provider = GeminiProvider(
        api_key="test-key",
        model="gemini-3.1-flash-lite",
        thinking_level="low",
        client=fake_client,
    )

    events = [
        event
        async for event in provider.stream_chat(
            [
                ChatTurn(role="user", content="Hi"),
                ChatTurn(role="assistant", content="Hey!"),
                ChatTurn(role="user", content="Say hello"),
            ],
            asyncio.Event(),
        )
    ]

    assert events == [
        ThinkingDeltaEvent(text="Plan step"),
        TextDeltaEvent(text="Hello "),
        TextDeltaEvent(text="world!"),
        UsageEvent(usage=events[-1].usage),  # type: ignore[union-attr]
    ]
    usage_event = events[-1]
    assert isinstance(usage_event, UsageEvent)
    assert usage_event.usage.input_tokens == 12
    assert usage_event.usage.output_tokens == 5
    assert usage_event.usage.thinking_tokens == 7
    assert fake_client.models.last_call is not None
    assert [c.role for c in fake_client.models.last_call["contents"]] == [
        "user",
        "model",
        "user",
    ]
    assert fake_client.models.last_call["config"].thinking_config.include_thoughts is True


async def test_gemini_provider_stops_when_cancel_event_is_set() -> None:
    chunks = [
        _make_chunk([SimpleNamespace(text="First", thought=False)]),
        _make_chunk([SimpleNamespace(text="Second", thought=False)]),
    ]
    provider = GeminiProvider(api_key="test-key", client=_FakeClient(chunks))
    cancel_event = asyncio.Event()

    received = []
    async for event in provider.stream_chat(
        [ChatTurn(role="user", content="Go")],
        cancel_event,
    ):
        received.append(event)
        cancel_event.set()

    assert received == [TextDeltaEvent(text="First")]


async def test_gemini_provider_wraps_sdk_error_in_provider_error() -> None:
    fake_client = _FakeClient([], error=RuntimeError("quota exceeded"))
    provider = GeminiProvider(api_key="test-key", client=fake_client)

    with pytest.raises(ProviderError, match="quota exceeded"):
        async for _event in provider.stream_chat(
            [ChatTurn(role="user", content="Hi")],
            asyncio.Event(),
        ):
            pass
