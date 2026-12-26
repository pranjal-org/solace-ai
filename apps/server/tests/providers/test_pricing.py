import pytest

from solace.providers.pricing import estimate_cost_usd


def test_estimate_cost_gemini_3_1_flash_lite_includes_thinking_at_output_rate() -> None:
    cost = estimate_cost_usd(
        "gemini-3.1-flash-lite",
        input_tokens=1_000_000,
        output_tokens=500_000,
        thinking_tokens=500_000,
    )
    assert cost == pytest.approx(1.75)


def test_estimate_cost_unknown_model_returns_none() -> None:
    assert (
        estimate_cost_usd("custom-unknown-model", input_tokens=100, output_tokens=50)
        is None
    )
