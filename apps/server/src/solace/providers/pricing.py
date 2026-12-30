from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ModelPricing:
    """Token pricing rates in USD per 1 million tokens."""

    input_per_1m_usd: float
    output_per_1m_usd: float


# Standard paid-tier rates (USD per 1M tokens).
# Gemini bills thinking/reasoning tokens at the output token rate.
MODEL_PRICING: dict[str, ModelPricing] = {
    "gemini-3.1-flash-lite": ModelPricing(
        input_per_1m_usd=0.25,
        output_per_1m_usd=1.50,
    ),
}


def estimate_cost_usd(
    model: str,
    input_tokens: int,
    output_tokens: int,
    thinking_tokens: int = 0,
) -> float | None:
    """Estimate USD cost for a single generation turn.

    Args:
        model: Model identifier used to generate the response.
        input_tokens: Number of prompt/input tokens consumed.
        output_tokens: Number of visible candidate output tokens generated.
        thinking_tokens: Number of reasoning/thinking tokens generated (billed
            at the output token rate).

    Returns:
        Estimated cost in USD, ``0.0`` for ``:free`` models, or ``None`` if no
        pricing entry exists for ``model``.
    """
    if model.endswith(":free"):
        return 0.0

    pricing = MODEL_PRICING.get(model)
    if pricing is None:
        return None

    billed_output_tokens = output_tokens + thinking_tokens
    cost = (
        input_tokens * pricing.input_per_1m_usd
        + billed_output_tokens * pricing.output_per_1m_usd
    ) / 1_000_000
    return cost
