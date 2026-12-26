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
    UsageEvent,
    UsageStats,
)


def _to_gemini_contents(messages: Sequence[ChatTurn]) -> list[types.Content]:
    """Convert normalized chat turns into Gemini ``types.Content`` objects."""
    contents: list[types.Content] = []
    for turn in messages:
        role = "model" if turn.role == "assistant" else "user"
        contents.append(
            types.Content(
                role=role,
                parts=[types.Part.from_text(text=turn.content)],
            )
        )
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

    def _build_config(self) -> types.GenerateContentConfig:
        """Build generation config requesting thought parts when supported."""
        thinking_kwargs: dict[str, Any] = {"include_thoughts": True}
        if self._thinking_level is not None:
            thinking_kwargs["thinking_level"] = self._thinking_level
        return types.GenerateContentConfig(
            thinking_config=types.ThinkingConfig(**thinking_kwargs)
        )

    async def stream_chat(
        self,
        messages: Sequence[ChatTurn],
        cancel_event: asyncio.Event,
    ) -> AsyncGenerator[StreamEvent, None]:
        """Stream thinking deltas, text deltas, and final usage from Gemini.

        Args:
            messages: Ordered conversation turns to send as Gemini contents.
            cancel_event: Event set when the client requests mid-stream cancellation.

        Yields:
            Normalized ``ThinkingDeltaEvent``, ``TextDeltaEvent``, and final
            ``UsageEvent`` items.

        Raises:
            ProviderError: If the Gemini SDK raises an error during streaming.
        """
        if cancel_event.is_set():
            return

        contents = _to_gemini_contents(messages)
        config = self._build_config()
        latest_usage: UsageStats | None = None

        # Gemini streams GenerateContentResponse chunks sequentially:
        #   chunk
        #     ├── candidates[0].content.parts[]
        #     │     ├── Part(thought=True,  text="...") -> ThinkingDeltaEvent
        #     │     └── Part(thought=False, text="...") -> TextDeltaEvent
        #     └── usage_metadata (cumulative; finalized on the last chunk)
        #           ├── prompt_token_count     -> input_tokens
        #           ├── candidates_token_count -> output_tokens
        #           └── thoughts_token_count   -> thinking_tokens
        #
        # Thought parts arrive only when include_thoughts=True (usually before
        # visible text parts). Usage is saved across chunks and emitted once as
        # a single UsageEvent after the stream finishes without cancellation.
        try:
            response_stream = await self._client.aio.models.generate_content_stream(
                model=self.model,
                contents=contents,
                config=config,
            )

            async for chunk in response_stream:
                if cancel_event.is_set():
                    return

                # 1. Inspect candidate parts and separate reasoning vs. visible text.
                candidates = getattr(chunk, "candidates", None) or []
                if candidates:
                    content = getattr(candidates[0], "content", None)
                    parts = getattr(content, "parts", None) or []
                    for part in parts:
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
