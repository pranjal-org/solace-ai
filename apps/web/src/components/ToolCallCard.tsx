import {
  AlertCircle,
  Ban,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Loader2,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ToolCall } from "../lib/api";

interface ToolCallCardProps {
  toolCall: ToolCall;
}

const STATUS_LABELS: Record<ToolCall["status"], string> = {
  pending_approval: "Waiting for approval",
  running: "Running...",
  complete: "Complete",
  denied: "Denied",
  error: "Error",
  cancelled: "Cancelled",
};

/**
 * Collapsible tool call and result card styled to match `ThinkingBlock`.
 * Auto-expands while running or on error; starts collapsed when complete,
 * denied, cancelled, or reloaded from history.
 */
export function ToolCallCard({ toolCall }: ToolCallCardProps) {
  const shouldAutoExpand =
    toolCall.status === "running" || toolCall.status === "error";
  const [expanded, setExpanded] = useState<boolean>(shouldAutoExpand);
  const userToggledRef = useRef(false);

  useEffect(() => {
    if (!userToggledRef.current) {
      setExpanded(shouldAutoExpand);
    }
  }, [shouldAutoExpand]);

  const handleToggle = () => {
    userToggledRef.current = true;
    setExpanded((prev) => !prev);
  };

  const renderStatusIcon = () => {
    switch (toolCall.status) {
      case "running":
        return (
          <Loader2
            className="h-3.5 w-3.5 animate-spin text-stone-500"
            aria-hidden="true"
          />
        );
      case "complete":
        return (
          <CheckCircle2
            className="h-3.5 w-3.5 text-emerald-600"
            aria-hidden="true"
          />
        );
      case "error":
        return (
          <AlertCircle
            className="h-3.5 w-3.5 text-rose-500"
            aria-hidden="true"
          />
        );
      case "denied":
      case "cancelled":
        return (
          <Ban className="h-3.5 w-3.5 text-amber-600" aria-hidden="true" />
        );
      default:
        return null;
    }
  };

  return (
    <div className="mb-2 rounded-xl border border-stone-200 bg-white">
      <button
        type="button"
        onClick={handleToggle}
        aria-expanded={expanded}
        className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs transition hover:bg-stone-50 rounded-xl"
      >
        {expanded ? (
          <ChevronDown
            className="h-3.5 w-3.5 shrink-0 text-stone-400"
            aria-hidden="true"
          />
        ) : (
          <ChevronRight
            className="h-3.5 w-3.5 shrink-0 text-stone-400"
            aria-hidden="true"
          />
        )}
        {renderStatusIcon()}
        <span className="rounded bg-stone-100 px-1.5 py-0.5 text-[11px] font-medium text-stone-600">
          {toolCall.server_name}
        </span>
        <code className="truncate font-mono text-[11px] text-stone-800">
          {toolCall.tool_name}
        </code>
        <span className="ml-auto shrink-0 text-[11px] text-stone-400">
          {STATUS_LABELS[toolCall.status]}
        </span>
      </button>

      {expanded && (
        <div className="space-y-2 border-t border-stone-100 px-3 py-2.5 text-xs">
          <div>
            <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-stone-400">
              Arguments
            </div>
            <pre className="max-h-40 overflow-auto rounded-lg bg-stone-50 p-2 font-mono text-[11px] leading-relaxed text-stone-700">
              {JSON.stringify(toolCall.arguments ?? {}, null, 2)}
            </pre>
          </div>

          {toolCall.result !== null && toolCall.result !== "" && (
            <div>
              <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-stone-400">
                Result
              </div>
              <pre className="max-h-60 overflow-auto rounded-lg bg-stone-50 p-2 font-mono text-[11px] leading-relaxed text-stone-700 whitespace-pre-wrap break-words">
                {toolCall.result}
              </pre>
            </div>
          )}

          {toolCall.error_detail && (
            <div>
              <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-rose-500">
                Error
              </div>
              <pre className="max-h-40 overflow-auto rounded-lg border border-rose-200 bg-rose-50 p-2 font-mono text-[11px] leading-relaxed text-rose-700 whitespace-pre-wrap break-words">
                {toolCall.error_detail}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
