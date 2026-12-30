import asyncio
import json

import httpx
import pytest

from solace.providers.base import (
    ChatTurn,
    ProviderError,
    TextDeltaEvent,
    ThinkingDeltaEvent,
    ToolCallEvent,
    ToolCallRequest,
    ToolDefinition,
    ToolResultItem,
    UsageEvent,
)
from solace.providers.openai_compat import OpenAICompatibleProvider


def _sse_response(lines: list[str], status_code: int = 200) -> httpx.Response:
    body = ("\n".join(lines) + "\n").encode("utf-8")
    return httpx.Response(
        status_code=status_code,
        headers={"content-type": "text/event-stream"},
        content=body,
    )


async def test_openai_compat_streams_reasoning_text_and_usage() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return _sse_response(
            [
                ": keep-alive",
                'data: {"choices":[{"delta":{"reasoning":"Plan step 1"}}]}',
                'data: {"choices":[{"delta":{"reasoning_content":" + 2"}}]}',
                'data: {"choices":[{"delta":{"content":"Hello "}}]}',
                'data: {"choices":[{"delta":{"content":"world"}}]}',
                'data: {"choices":[],"usage":{"prompt_tokens":120,"completion_tokens":30,"completion_tokens_details":{"reasoning_tokens":18}}}',
                "data: [DONE]",
            ]
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAICompatibleProvider(
            api_key="or-secret",
            model="z-ai/glm-5.3:free",
            base_url="https://openrouter.ai/api/v1",
            provider_name="openrouter",
            client=client,
        )
        events = [
            ev
            async for ev in provider.stream_chat(
                [ChatTurn(role="user", content="Hi")],
                asyncio.Event(),
            )
        ]

    assert captured["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert captured["auth"] == "Bearer or-secret"
    req_body = captured["body"]
    assert isinstance(req_body, dict)
    assert req_body["model"] == "z-ai/glm-5.3:free"
    assert req_body["stream"] is True
    assert req_body["stream_options"] == {"include_usage": True}

    assert [e for e in events if isinstance(e, ThinkingDeltaEvent)] == [
        ThinkingDeltaEvent(text="Plan step 1"),
        ThinkingDeltaEvent(text=" + 2"),
    ]
    assert [e for e in events if isinstance(e, TextDeltaEvent)] == [
        TextDeltaEvent(text="Hello "),
        TextDeltaEvent(text="world"),
    ]
    usage_events = [e for e in events if isinstance(e, UsageEvent)]
    assert len(usage_events) == 1
    assert usage_events[0].usage.input_tokens == 120
    assert usage_events[0].usage.output_tokens == 30
    assert usage_events[0].usage.thinking_tokens == 18


async def test_openai_compat_accumulates_parallel_tool_calls_and_roundtrips_signature() -> None:
    captured_bodies: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_bodies.append(json.loads(request.content.decode("utf-8")))
        if len(captured_bodies) == 1:
            return _sse_response(
                [
                    'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1","type":"function","function":{"name":"mcp__web__web_search","arguments":"{\\"query\\":"},"extra_content":{"google":{"thought_signature":"sig-abc"}}}]}}]}',
                    'data: {"choices":[{"delta":{"tool_calls":[{"index":1,"id":"c2","type":"function","function":{"name":"mcp__web__read_webpage","arguments":"{\\"url\\":\\"https://example.com\\"}"}}]}}]}',
                    'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":" \\"ipl\\"}"}}]},"finish_reason":"tool_calls"}]}',
                    "data: [DONE]",
                ]
            )
        return _sse_response(
            [
                'data: {"choices":[{"delta":{"content":"Done"}}]}',
                "data: [DONE]",
            ]
        )

    tools = [
        ToolDefinition(
            name="mcp__web__web_search",
            description="Search web",
            parameters={
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "type": "object",
                "properties": {"query": {"type": "string"}},
            },
        )
    ]

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAICompatibleProvider(
            api_key="gem-key",
            model="gemini-3.1-flash-lite",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            provider_name="gemini",
            extra_body={"google": {"thinking_config": {"include_thoughts": True}}},
            client=client,
        )
        first_events = [
            ev
            async for ev in provider.stream_chat(
                [ChatTurn(role="user", content="Research IPL")],
                asyncio.Event(),
                tools=tools,
            )
        ]

        tool_events = [ev for ev in first_events if isinstance(ev, ToolCallEvent)]
        assert tool_events == [
            ToolCallEvent(
                call=ToolCallRequest(
                    call_id="c1",
                    name="mcp__web__web_search",
                    arguments={"query": "ipl"},
                    thought_signature="sig-abc",
                )
            ),
            ToolCallEvent(
                call=ToolCallRequest(
                    call_id="c2",
                    name="mcp__web__read_webpage",
                    arguments={"url": "https://example.com"},
                    thought_signature=None,
                )
            ),
        ]

        # Round-trip tool call (with thought_signature) and tool results back.
        history = [
            ChatTurn(role="user", content="Research IPL"),
            ChatTurn(
                role="assistant",
                tool_calls=tuple(ev.call for ev in tool_events),
            ),
            ChatTurn(
                role="user",
                tool_results=(
                    ToolResultItem(call_id="c1", name="mcp__web__web_search", content="results"),
                    ToolResultItem(call_id="c2", name="mcp__web__read_webpage", content="page"),
                ),
            ),
        ]
        second_events = [
            ev async for ev in provider.stream_chat(history, asyncio.Event(), tools=tools)
        ]

    assert second_events == [TextDeltaEvent(text="Done")]

    # First call stripped $schema and passed extra_body.
    first_body = captured_bodies[0]
    sent_tools = first_body["tools"]
    assert isinstance(sent_tools, list)
    assert "$schema" not in sent_tools[0]["function"]["parameters"]
    assert first_body["extra_body"] == {
        "google": {"thinking_config": {"include_thoughts": True}}
    }

    # Second call echoed thought_signature and formatted tool result messages.
    sent_messages = captured_bodies[1]["messages"]
    assert isinstance(sent_messages, list)
    assert sent_messages[1]["tool_calls"][0]["extra_content"] == {
        "google": {"thought_signature": "sig-abc"}
    }
    assert "extra_content" not in sent_messages[1]["tool_calls"][1]
    assert sent_messages[2] == {"role": "tool", "content": "results", "tool_call_id": "c1"}
    assert sent_messages[3] == {"role": "tool", "content": "page", "tool_call_id": "c2"}


async def test_openai_compat_cancel_stops_stream() -> None:
    cancel_event = asyncio.Event()

    def handler(_request: httpx.Request) -> httpx.Response:
        return _sse_response(
            [
                'data: {"choices":[{"delta":{"content":"First"}}]}',
                'data: {"choices":[{"delta":{"content":"Second"}}]}',
                "data: [DONE]",
            ]
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAICompatibleProvider(
            api_key="test-key",
            model="z-ai/glm-5.3:free",
            base_url="https://openrouter.ai/api/v1",
            client=client,
        )
        received: list[str] = []
        async for ev in provider.stream_chat(
            [ChatTurn(role="user", content="Hi")],
            cancel_event,
        ):
            if isinstance(ev, TextDeltaEvent):
                received.append(ev.text)
                cancel_event.set()

    assert received == ["First"]


async def test_openai_compat_http_429_and_sse_error_hide_api_key() -> None:
    secret = "sk-or-v1-super-secret-value"

    def rate_limit_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code=429,
            json={"error": {"message": "Rate limit exceeded: free-models-per-day"}},
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(rate_limit_handler)
    ) as client:
        provider = OpenAICompatibleProvider(
            api_key=secret,
            model="z-ai/glm-5.3:free",
            base_url="https://openrouter.ai/api/v1",
            provider_name="openrouter",
            client=client,
        )
        with pytest.raises(ProviderError, match="HTTP 429.*Rate limit exceeded") as exc_info:
            async for _ in provider.stream_chat(
                [ChatTurn(role="user", content="Hi")],
                asyncio.Event(),
            ):
                pass
        assert secret not in str(exc_info.value)

    def stream_error_handler(_request: httpx.Request) -> httpx.Response:
        return _sse_response(
            ['data: {"error":{"message":"Provider overloaded"}}', "data: [DONE]"]
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(stream_error_handler)
    ) as client:
        provider = OpenAICompatibleProvider(
            api_key=secret,
            model="z-ai/glm-5.3:free",
            base_url="https://openrouter.ai/api/v1",
            provider_name="openrouter",
            client=client,
        )
        with pytest.raises(ProviderError, match="Provider overloaded") as exc_info:
            async for _ in provider.stream_chat(
                [ChatTurn(role="user", content="Hi")],
                asyncio.Event(),
            ):
                pass
        assert secret not in str(exc_info.value)
