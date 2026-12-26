import { Coins } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ThreadUsageResponse } from "../lib/api";
import {
  formatCompactTokens,
  formatEstimatedCost,
  formatExactNumber,
} from "../lib/format";

interface UsageBadgeProps {
  usage: ThreadUsageResponse | null;
}

/**
 * Compact header pill displaying per-thread token total and estimated USD cost,
 * with a click-to-open breakdown popover for input, output, and thinking tokens.
 */
export function UsageBadge({ usage }: UsageBadgeProps) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) {
      return;
    }

    const handlePointerDown = (event: MouseEvent) => {
      if (
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
      ) {
        setOpen(false);
      }
    };

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
      }
    };

    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open]);

  // Close popover if switching to a thread without usage.
  useEffect(() => {
    if (!usage || usage.total_tokens === 0) {
      setOpen(false);
    }
  }, [usage]);

  if (!usage || usage.total_tokens === 0) {
    return null;
  }

  const costLabel = formatEstimatedCost(
    usage.estimated_cost_usd,
    usage.unpriced_messages,
  );

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        aria-expanded={open}
        aria-label="View thread token usage and estimated cost"
        title="Click for token & cost breakdown"
        className="inline-flex items-center gap-1.5 rounded-md border border-stone-200 bg-stone-50 px-2 py-0.5 font-mono text-[11px] text-stone-600 transition hover:border-stone-300 hover:bg-stone-100 hover:text-stone-900"
      >
        <Coins className="h-3 w-3 text-stone-400" aria-hidden="true" />
        <span className="sm:hidden">
          {formatCompactTokens(usage.total_tokens)} tok
        </span>
        <span className="hidden sm:inline">
          {formatExactNumber(usage.total_tokens)} tok · {costLabel}
        </span>
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="Thread usage breakdown"
          className="absolute right-0 top-full z-20 mt-1.5 w-60 rounded-xl border border-stone-200 bg-white p-3 text-xs shadow-lg"
        >
          <div className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-stone-400">
            Thread usage
          </div>

          <dl className="space-y-1.5">
            <div className="flex items-center justify-between text-stone-600">
              <dt>Input tokens</dt>
              <dd className="font-mono text-stone-800">
                {formatExactNumber(usage.input_tokens)}
              </dd>
            </div>
            <div className="flex items-center justify-between text-stone-600">
              <dt>Output tokens</dt>
              <dd className="font-mono text-stone-800">
                {formatExactNumber(usage.output_tokens)}
              </dd>
            </div>
            {usage.thinking_tokens > 0 && (
              <div className="flex items-center justify-between text-stone-600">
                <dt>Thinking tokens</dt>
                <dd className="font-mono text-stone-800">
                  {formatExactNumber(usage.thinking_tokens)}
                </dd>
              </div>
            )}
            <div className="flex items-center justify-between border-t border-stone-100 pt-1.5 font-medium text-stone-900">
              <dt>Total tokens</dt>
              <dd className="font-mono">
                {formatExactNumber(usage.total_tokens)}
              </dd>
            </div>
            <div className="flex items-center justify-between font-medium text-stone-900">
              <dt>Estimated cost</dt>
              <dd className="font-mono">{costLabel}</dd>
            </div>
          </dl>

          {usage.unpriced_messages > 0 && (
            <p className="mt-2 border-t border-stone-100 pt-2 text-[11px] text-stone-400">
              Excludes {usage.unpriced_messages} unpriced{" "}
              {usage.unpriced_messages === 1 ? "message" : "messages"}.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
