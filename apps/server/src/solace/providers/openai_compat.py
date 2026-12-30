import asyncio
import json
from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass
from typing import Any

import httpx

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

_UNSUPPORTED_SCHEMA_KEYS = {"$schema", "$id"}
_DEFAULT_TIMEOUT = httpx.Timeout(connect=15.0, read=120.0, write=30.0, pool=15.0)
_MAX_ERROR_BODY_CHARS = 300


def _sanitize_json_schema(schema: Any) -> Any:
    """Recursively strip JSON Schema metadata keys rejected by some providers."""
    if isinstance(schema, dict):
        return {
            key: _sanitize_json_schema(value)
            for key, value in schema.items()
            if key not in _UNSUPPORTED_SCHEMA_KEYS
        }
    if isinstance(schema, list):
        return [_sanitize_json_schema(item) for item in schema]
    return schema


def _to_openai_tools(
    tools: Sequence[ToolDefinition] | None,
) -> list[dict[str, Any]] | None:
    """Convert normalized tool definitions into OpenAI function tool entries."""
    if not tools:
        return None
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description or "",
                "parameters": (
                    _sanitize_json_schema(tool.parameters)
                    if tool.parameters
                    else {"type": "object", "properties": {}}
                ),
            },
        }
        for tool in tools
    ]


def _to_openai_messages(messages: Sequence[ChatTurn]) -> list[dict[str, Any]]:
    """Convert normalized chat turns into OpenAI Chat Completions messages."""
    payload: list[dict[str, Any]] = []
    for turn in messages:
        if turn.role == "assistant":
            msg: dict[str, Any] = {
                "role": "assistant",
                "content": turn.content or None,
            }
            if turn.tool_calls:
                calls: list[dict[str, Any]] = []
                for tc in turn.tool_calls:
                    entry: dict[str, Any] = {
                        "type": "function",
                        "function": {
                            "name": tc.name,
                            "arguments": json.dumps(tc.arguments or {}),
                        },
                    }
                    if tc.call_id is not None:
                        entry["id"] = tc.call_id
                    if tc.thought_signature is not None:
                        entry["extra_content"] = {
                            "google": {"thought_signature": tc.thought_signature}
                        }
                    calls.append(entry)
                msg["tool_calls"] = calls
            payload.append(msg)
            continue

        # User turn: text message and/or tool execution results.
        if turn.tool_results:
            for tr in turn.tool_results:
                tool_msg: dict[str, Any] = {
                    "role": "tool",
                    "content": tr.content,
                }
                if tr.call_id is not None:
                    tool_msg["tool_call_id"] = tr.call_id
                payload.append(tool_msg)
        if turn.content or not turn.tool_results:
            payload.append({"role": "user", "content": turn.content})

    return payload


def _extract_thought_signature(node: dict[str, Any]) -> str | None:
    """Extract Gemini 3's opaque ``thought_signature`` from ``extra_content``."""
    extra = node.get("extra_content")
    if not isinstance(extra, dict):
        return None
    google = extra.get("google")
    if not isinstance(google, dict):
        return None
    sig = google.get("thought_signature")
    return sig if isinstance(sig, str) and sig else None


def _extract_usage(usage: Any) -> UsageStats | None:
    """Extract normalized token counts from an OpenAI-compatible ``usage`` dict."""
    if not isinstance(usage, dict):
        return None
    prompt_tokens = usage.get("prompt_tokens")
    completion_tokens = usage.get("completion_tokens")
    if prompt_tokens is None and completion_tokens is None:
        return None
    details = usage.get("completion_tokens_details")
    reasoning_tokens = (
        details.get("reasoning_tokens") if isinstance(details, dict) else 0
    )
    return UsageStats(
        input_tokens=int(prompt_tokens or 0),
        output_tokens=int(completion_tokens or 0),
        thinking_tokens=int(reasoning_tokens or 0),
    )


def _format_error_message(error_obj: Any) -> str:
    """Extract a concise human-readable message from an API error payload."""
    if isinstance(error_obj, dict):
        message = error_obj.get("message")
        if isinstance(message, str) and message.strip():
            return message.strip()[:_MAX_ERROR_BODY_CHARS]
    if isinstance(error_obj, str) and error_obj.strip():
        return error_obj.strip()[:_MAX_ERROR_BODY_CHARS]
    return json.dumps(error_obj)[:_MAX_ERROR_BODY_CHARS]


@dataclass
class _PendingToolCall:
    call_id: str | None = None
    name: str = ""
    arguments_buffer: str = ""
    thought_signature: str | None = None

    def to_request(self) -> ToolCallRequest:
        """Finalize accumulated SSE fragments into a ``ToolCallRequest``."""
        try:
            parsed = json.loads(self.arguments_buffer) if self.arguments_buffer else {}
        except json.JSONDecodeError:
            parsed = {}
        args = parsed if isinstance(parsed, dict) else {}
        return ToolCallRequest(
            call_id=self.call_id,
            name=self.name,
            arguments=args,
            thought_signature=self.thought_signature,
        )


class OpenAICompatibleProvider(LLMProvider):
    """Streaming LLMProvider for OpenAI-compatible Chat Completions endpoints.

    Supports Google AI Studio (Gemini), OpenRouter, Groq, Cerebras, Ollama,
    and other endpoints implementing ``POST /chat/completions`` with SSE.
    """

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        base_url: str,
        provider_name: str = "openai_compat",
        extra_body: dict[str, Any] | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.name = provider_name
        self.model = model
        self._api_key = api_key
        self._endpoint = f"{base_url.rstrip('/')}/chat/completions"
        self._extra_body = dict(extra_body) if extra_body else None
        self._client = client

    def _build_body(
        self,
        messages: Sequence[ChatTurn],
        tools: Sequence[ToolDefinition] | None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": _to_openai_messages(messages),
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        openai_tools = _to_openai_tools(tools)
        if openai_tools is not None:
            body["tools"] = openai_tools
        if self._extra_body:
            body["extra_body"] = self._extra_body
        return body

    async def stream_chat(
        self,
        messages: Sequence[ChatTurn],
        cancel_event: asyncio.Event,
        tools: Sequence[ToolDefinition] | None = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        """Stream thinking deltas, text deltas, tool calls, and final usage."""
        if cancel_event.is_set():
            return

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        body = self._build_body(messages, tools)
        latest_usage: UsageStats | None = None
        pending_calls: dict[int, _PendingToolCall] = {}

        def _flush_tool_calls() -> list[ToolCallEvent]:
            events = [
                ToolCallEvent(call=pending_calls[idx].to_request())
                for idx in sorted(pending_calls)
                if pending_calls[idx].name
            ]
            pending_calls.clear()
            return events

        owned_client = self._client is None
        client = (
            self._client
            if self._client is not None
            else httpx.AsyncClient(timeout=_DEFAULT_TIMEOUT)
        )
        try:
            async with client.stream(
                "POST",
                self._endpoint,
                headers=headers,
                json=body,
            ) as response:
                if response.status_code >= 400:
                    raw = (await response.aread()).decode("utf-8", errors="replace")
                    detail = raw.strip()[:_MAX_ERROR_BODY_CHARS]
                    try:
                        parsed_err = json.loads(raw)
                        if isinstance(parsed_err, dict) and "error" in parsed_err:
                            detail = _format_error_message(parsed_err["error"])
                    except json.JSONDecodeError:
                        pass
                    label = detail or response.reason_phrase or "Upstream error"
                    raise ProviderError(
                        f"{self.name} request failed (HTTP {response.status_code}): {label}"
                    )

                async for line in response.aiter_lines():
                    if cancel_event.is_set():
                        return
                    if not line or line.startswith(":") or not line.startswith("data:"):
                        continue

                    data_str = line[5:].strip()
                    if not data_str:
                        continue
                    if data_str == "[DONE]":
                        break

                    try:
                        chunk = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue

                    if not isinstance(chunk, dict):
                        continue

                    if "error" in chunk and chunk["error"] is not None:
                        raise ProviderError(
                            f"{self.name} stream error: {_format_error_message(chunk['error'])}"
                        )

                    usage = _extract_usage(chunk.get("usage"))
                    if usage is not None:
                        latest_usage = usage

                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    choice = choices[0]
                    delta = choice.get("delta") or {}

                    reasoning = delta.get("reasoning") or delta.get("reasoning_content")
                    if isinstance(reasoning, str) and reasoning:
                        yield ThinkingDeltaEvent(text=reasoning)

                    content = delta.get("content")
                    if isinstance(content, str) and content:
                        yield TextDeltaEvent(text=content)

                    delta_sig = _extract_thought_signature(delta)
                    for tc_chunk in delta.get("tool_calls") or []:
                        if not isinstance(tc_chunk, dict):
                            continue
                        idx = int(tc_chunk.get("index", 0))
                        entry = pending_calls.setdefault(idx, _PendingToolCall())
                        tc_id = tc_chunk.get("id")
                        if isinstance(tc_id, str) and tc_id:
                            entry.call_id = tc_id
                        fn = tc_chunk.get("function")
                        if isinstance(fn, dict):
                            fn_name = fn.get("name")
                            if isinstance(fn_name, str) and fn_name:
                                entry.name += fn_name
                            fn_args = fn.get("arguments")
                            if isinstance(fn_args, str) and fn_args:
                                entry.arguments_buffer += fn_args
                        tc_sig = _extract_thought_signature(tc_chunk) or delta_sig
                        if tc_sig:
                            entry.thought_signature = tc_sig

                    if choice.get("finish_reason") == "tool_calls" and pending_calls:
                        for event in _flush_tool_calls():
                            yield event

            if cancel_event.is_set():
                return

            for event in _flush_tool_calls():
                yield event

            if latest_usage is not None:
                yield UsageEvent(usage=latest_usage)
        except ProviderError:
            raise
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.name} request failed: {exc}") from exc
        finally:
            if owned_client:
                await client.aclose()
