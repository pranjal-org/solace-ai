import asyncio
from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class ChatTurn:
    """Provider-agnostic representation of a single conversation turn."""

    role: Literal["user", "assistant"]
    content: str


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
class UsageEvent:
    """Normalized token usage summary emitted at the end of a stream."""

    usage: UsageStats


StreamEvent = ThinkingDeltaEvent | TextDeltaEvent | UsageEvent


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
    ) -> AsyncGenerator[StreamEvent, None]:
        """Stream normalized events for a multi-turn chat conversation.

        Args:
            messages: Prior and current conversation turns ordered chronologically.
            cancel_event: Event set by the run registry when the user cancels the run.

        Yields:
            Normalized ``StreamEvent`` objects (thinking deltas, text deltas, usage).

        Raises:
            ProviderError: If the upstream provider rejects or interrupts the call.
        """
        yield  # pragma: no cover
