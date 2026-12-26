import asyncio
from collections.abc import AsyncGenerator, Sequence
from typing import Any

from google import genai
from google.genai import types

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


def _sanitize_json_schema(schema: Any) -> Any:
    """Recursively strip JSON Schema metadata keys rejected by Gemini."""
    if isinstance(schema, dict):
        return {
            key: _sanitize_json_schema(value)
            for key, value in schema.items()
            if key not in _UNSUPPORTED_SCHEMA_KEYS
        }
    if isinstance(schema, list):
        return [_sanitize_json_schema(item) for item in schema]
    return schema


def _to_gemini_tools(
    tools: Sequence[ToolDefinition] | None,
) -> list[types.Tool] | None:
    """Convert normalized tool definitions into Gemini ``FunctionDeclaration`` objects."""
    if not tools:
        return None
    declarations: list[types.FunctionDeclaration] = []
    for tool in tools:
        schema = (
            _sanitize_json_schema(tool.parameters)
            if tool.parameters
            else {"type": "object", "properties": {}}
        )
        declarations.append(
            types.FunctionDeclaration(
                name=tool.name,
                description=tool.description or "",
                parameters_json_schema=schema,
            )
        )
    return [types.Tool(function_declarations=declarations)]


def _to_gemini_contents(messages: Sequence[ChatTurn]) -> list[types.Content]:
    """Convert normalized chat turns (including tool calls/results) to Gemini contents."""
    contents: list[types.Content] = []
    for turn in messages:
        role = "model" if turn.role == "assistant" else "user"
        parts: list[types.Part] = []

        if turn.content:
            parts.append(types.Part.from_text(text=turn.content))

        for tc in turn.tool_calls:
            fc_kwargs: dict[str, Any] = {
                "name": tc.name,
                "args": dict(tc.arguments or {}),
            }
            if tc.call_id is not None:
                fc_kwargs["id"] = tc.call_id
            part_kwargs: dict[str, Any] = {
                "function_call": types.FunctionCall(**fc_kwargs),
            }
            if tc.thought_signature is not None:
                part_kwargs["thought_signature"] = tc.thought_signature
            parts.append(types.Part(**part_kwargs))

        for tr in turn.tool_results:
            response_body = (
                {"error": tr.content} if tr.is_error else {"result": tr.content}
            )
            parts.append(
                types.Part.from_function_response(
                    name=tr.name,
                    response=response_body,
                    id=tr.call_id,
                )
            )

        if not parts:
            parts.append(types.Part.from_text(text=""))

        contents.append(types.Content(role=role, parts=parts))
    return contents


def _extract_usage(metadata: Any) -> UsageStats | None:
    """Extract token counts from a Gemini ``usage_metadata`` object."""
    if metadata is None:
        return None
    prompt_tokens = getattr(metadata, "prompt_token_count", None)
    output_tokens = getattr(metadata, "candidates_token_count", None)
    if prompt_tokens is None and output_tokens is None:
        return None
    thinking_tokens = getattr(metadata, "thoughts_token_count", None) or 0
    return UsageStats(
        input_tokens=int(prompt_tokens or 0),
        output_tokens=int(output_tokens or 0),
        thinking_tokens=int(thinking_tokens),
    )


class GeminiProvider(LLMProvider):
    """LLMProvider implementation backed by Google's ``google-genai`` SDK."""

    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-3.1-flash-lite",
        thinking_level: str | None = None,
        client: Any | None = None,
    ) -> None:
        """Initialize the Gemini provider.

        Args:
            api_key: Gemini API key from server configuration.
            model: Gemini model identifier (e.g., ``gemini-3.1-flash-lite``).
            thinking_level: Optional Gemini thinking level
                (``minimal`` | ``low`` | ``medium`` | ``high``).
            client: Optional pre-constructed ``genai.Client`` override (used in tests).
        """
        self.model = model
        self._thinking_level = thinking_level
        self._client = client if client is not None else genai.Client(api_key=api_key)

    def _build_config(
        self,
        tools: Sequence[ToolDefinition] | None = None,
    ) -> types.GenerateContentConfig:
        """Build generation config requesting thought parts and optional tools."""
        thinking_kwargs: dict[str, Any] = {"include_thoughts": True}
        if self._thinking_level is not None:
            thinking_kwargs["thinking_level"] = self._thinking_level

        config_kwargs: dict[str, Any] = {
            "thinking_config": types.ThinkingConfig(**thinking_kwargs)
        }
        gemini_tools = _to_gemini_tools(tools)
        if gemini_tools is not None:
            config_kwargs["tools"] = gemini_tools
        return types.GenerateContentConfig(**config_kwargs)

    async def stream_chat(
        self,
        messages: Sequence[ChatTurn],
        cancel_event: asyncio.Event,
        tools: Sequence[ToolDefinition] | None = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        """Stream thinking deltas, text deltas, tool calls, and final usage from Gemini.

        Args:
            messages: Ordered conversation turns to send as Gemini contents.
            cancel_event: Event set when the client requests mid-stream cancellation.
            tools: Optional tool definitions available for function calling.

        Yields:
            Normalized ``ThinkingDeltaEvent``, ``TextDeltaEvent``,
            ``ToolCallEvent``, and final ``UsageEvent`` items.

        Raises:
            ProviderError: If the Gemini SDK raises an error during streaming.
        """
        if cancel_event.is_set():
            return

        contents = _to_gemini_contents(messages)
        config = self._build_config(tools)
        latest_usage: UsageStats | None = None

        # Gemini streams GenerateContentResponse chunks sequentially:
        #   chunk
        #     ├── candidates[0].content.parts[]
        #     │     ├── Part(thought=True, text="...")        -> ThinkingDeltaEvent
        #     │     ├── Part(thought=False, text="...")       -> TextDeltaEvent
        #     │     └── Part(function_call=..., sig=...)      -> ToolCallEvent
        #     └── usage_metadata (cumulative; finalized on the last chunk)
        #           ├── prompt_token_count     -> input_tokens
        #           ├── candidates_token_count -> output_tokens
        #           └── thoughts_token_count   -> thinking_tokens
        try:
            response_stream = await self._client.aio.models.generate_content_stream(
                model=self.model,
                contents=contents,
                config=config,
            )

            async for chunk in response_stream:
                if cancel_event.is_set():
                    return

                # 1. Inspect candidate parts for reasoning, text, and tool calls.
                candidates = getattr(chunk, "candidates", None) or []
                if candidates:
                    content = getattr(candidates[0], "content", None)
                    parts = getattr(content, "parts", None) or []
                    for part in parts:
                        fc = getattr(part, "function_call", None)
                        if fc is not None and getattr(fc, "name", None):
                            raw_args = getattr(fc, "args", None) or {}
                            args = dict(raw_args) if isinstance(raw_args, dict) else {}
                            yield ToolCallEvent(
                                call=ToolCallRequest(
                                    call_id=getattr(fc, "id", None),
                                    name=fc.name,
                                    arguments=args,
                                    # Opaque reasoning token emitted by Gemini 3;
                                    # must be echoed back verbatim with the tool result.
                                    thought_signature=getattr(
                                        part, "thought_signature", None
                                    ),
                                )
                            )
                            continue

                        text = getattr(part, "text", None)
                        if not text:
                            continue
                        if getattr(part, "thought", False):
                            yield ThinkingDeltaEvent(text=text)
                        else:
                            yield TextDeltaEvent(text=text)

                # 2. Track the latest usage metadata (Gemini fills totals on the final chunk).
                usage = _extract_usage(getattr(chunk, "usage_metadata", None))
                if usage is not None:
                    latest_usage = usage

                if cancel_event.is_set():
                    return
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError(
                f"Gemini request failed: {exc}"
            ) from exc

        if latest_usage is not None:
            yield UsageEvent(usage=latest_usage)
