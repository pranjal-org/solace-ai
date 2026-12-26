import asyncio
from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass
from typing import Any, Literal


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    """Provider-agnostic tool/function schema passed to an LLM.

    Attributes:
        name: Unique qualified function name exposed to the model
            (e.g., ``mcp__local_notes__read_file``).
        description: Human-readable summary helping the model decide when to
            invoke the tool.
        parameters: JSON Schema describing the tool's expected argument object.
    """

    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ToolCallRequest:
    """Normalized tool/function call emitted by a model during generation.

    Attributes:
        call_id: Provider-assigned identifier linking this call to its matching
            ``ToolResultItem`` (``None`` for providers/calls that omit IDs).
        name: Qualified tool name the model wants to invoke.
        arguments: Parsed JSON arguments matching the tool's input schema.
        thought_signature: Opaque encrypted reasoning state returned by Gemini 3
            alongside a ``function_call``; must be echoed back unchanged on the
            next turn so Gemini can continue its reasoning chain.
    """

    call_id: str | None
    name: str
    arguments: dict[str, Any]
    thought_signature: bytes | None = None


@dataclass(frozen=True, slots=True)
class ToolResultItem:
    """Normalized tool execution result fed back to the model.

    Attributes:
        call_id: Matching ``ToolCallRequest.call_id`` (if provided by the model).
        name: Qualified tool name that produced this result.
        content: Text/JSON output (or error/denial message) returned to the model.
        is_error: ``True`` if execution failed, timed out, or was denied by the user.
    """

    call_id: str | None
    name: str
    content: str
    is_error: bool = False


@dataclass(frozen=True, slots=True)
class ChatTurn:
    """Provider-agnostic representation of a single conversation turn."""

    role: Literal["user", "assistant"]
    content: str = ""
    tool_calls: tuple[ToolCallRequest, ...] = ()
    tool_results: tuple[ToolResultItem, ...] = ()


@dataclass(frozen=True, slots=True)
class UsageStats:
    """Token counts reported by a provider for a single generation turn."""

    input_tokens: int
    output_tokens: int
    thinking_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        """Total tokens consumed including prompt, visible output, and thinking."""
        return self.input_tokens + self.output_tokens + self.thinking_tokens


@dataclass(frozen=True, slots=True)
class ThinkingDeltaEvent:
    """Normalized chunk of model reasoning/thinking text."""

    text: str


@dataclass(frozen=True, slots=True)
class TextDeltaEvent:
    """Normalized chunk of assistant response text."""

    text: str


@dataclass(frozen=True, slots=True)
class ToolCallEvent:
    """Normalized tool call request emitted by the model."""

    call: ToolCallRequest


@dataclass(frozen=True, slots=True)
class UsageEvent:
    """Normalized token usage summary emitted at the end of a stream."""

    usage: UsageStats


StreamEvent = ThinkingDeltaEvent | TextDeltaEvent | ToolCallEvent | UsageEvent


class ProviderError(Exception):
    """Normalized error raised when an LLM provider fails during generation."""

    def __init__(self, message: str) -> None:
        """Initialize a provider error with a safe user-facing message.

        Args:
            message: Human-readable error description free of secrets.
        """
        super().__init__(message)
        self.message = message


class LLMProvider(ABC):
    """Abstract interface implemented by all LLM providers."""

    name: str
    model: str

    @abstractmethod
    async def stream_chat(
        self,
        messages: Sequence[ChatTurn],
        cancel_event: asyncio.Event,
        tools: Sequence[ToolDefinition] | None = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        """Stream normalized events for a multi-turn chat conversation.

        Args:
            messages: Prior and current conversation turns ordered chronologically.
            cancel_event: Event set by the run registry when the user cancels the run.
            tools: Optional tool definitions the model may invoke.

        Yields:
            Normalized ``StreamEvent`` objects (thinking deltas, text deltas,
            tool calls, usage).

        Raises:
            ProviderError: If the upstream provider rejects or interrupts the call.
        """
        yield  # pragma: no cover
