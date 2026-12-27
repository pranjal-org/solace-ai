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
 * with a frosted click-to-open breakdown popover.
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
        className="inline-flex items-center gap-1.5 rounded-full bg-[#F5F5F7] px-2.5 py-1 font-mono text-[11px] font-medium text-[#6E6E73] ring-1 ring-black/[0.04] transition hover:bg-[#E8E8ED] hover:text-[#1D1D1F]"
      >
        <Coins className="h-3 w-3 text-[#86868B]" aria-hidden="true" />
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
          className="animate-popover-in absolute right-0 top-full z-20 mt-2 w-60 rounded-2xl bg-white/95 p-3.5 text-xs shadow-[0_4px_16px_rgba(0,0,0,0.08),0_18px_40px_rgba(0,0,0,0.09)] ring-1 ring-black/[0.07] backdrop-blur-xl"
        >
          <div className="mb-2.5 text-[10.5px] font-semibold uppercase tracking-[0.04em] text-[#86868B]">
            Thread usage
          </div>

          <dl className="space-y-1.5">
            <div className="flex items-center justify-between text-[#6E6E73]">
              <dt>Input tokens</dt>
              <dd className="font-mono text-[#1D1D1F]">
                {formatExactNumber(usage.input_tokens)}
              </dd>
            </div>
            <div className="flex items-center justify-between text-[#6E6E73]">
              <dt>Output tokens</dt>
              <dd className="font-mono text-[#1D1D1F]">
                {formatExactNumber(usage.output_tokens)}
              </dd>
            </div>
            {usage.thinking_tokens > 0 && (
              <div className="flex items-center justify-between text-[#6E6E73]">
                <dt>Thinking tokens</dt>
                <dd className="font-mono text-[#1D1D1F]">
                  {formatExactNumber(usage.thinking_tokens)}
                </dd>
              </div>
            )}
            <div className="flex items-center justify-between border-t border-black/[0.06] pt-2 font-medium text-[#1D1D1F]">
              <dt>Total tokens</dt>
              <dd className="font-mono">
                {formatExactNumber(usage.total_tokens)}
              </dd>
            </div>
            <div className="flex items-center justify-between font-medium text-[#1D1D1F]">
              <dt>Estimated cost</dt>
              <dd className="font-mono">{costLabel}</dd>
            </div>
          </dl>

          {usage.unpriced_messages > 0 && (
            <p className="mt-2.5 border-t border-black/[0.06] pt-2 text-[11px] text-[#86868B]">
              Excludes {usage.unpriced_messages} unpriced{" "}
              {usage.unpriced_messages === 1 ? "message" : "messages"}.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
