/** Format a numeric count with locale-appropriate thousands separators. */
export function formatExactNumber(value: number): string {
  return value.toLocaleString("en-US");
}

/** Format a token count compactly for header pills (e.g., `145`, `1.2k`, `1.4M`). */
export function formatCompactTokens(value: number): string {
  if (value >= 1_000_000) {
    return `${(value / 1_000_000).toFixed(1).replace(/\.0$/, "")}M`;
  }
  if (value >= 1_000) {
    return `${(value / 1_000).toFixed(1).replace(/\.0$/, "")}k`;
  }
  return String(value);
}

/**
 * Format an estimated USD cost readout with adaptive precision so small
 * per-turn Gemini Flash Lite charges remain legible instead of rounding to `$0.00`.
 */
export function formatEstimatedCost(
  usd: number | null,
  unpricedMessages = 0,
): string {
  if (usd === null || (usd === 0 && unpricedMessages > 0)) {
    return "—";
  }
  if (usd === 0) {
    return "$0.00";
  }
  if (usd < 0.0001) {
    return "<$0.0001";
  }
  if (usd < 0.01) {
    return `$${usd.toFixed(4)}`;
  }
  if (usd < 1) {
    return `$${usd.toFixed(3)}`;
  }
  return `$${usd.toFixed(2)}`;
}
