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
import { MarkdownContent } from "./MarkdownContent";

function isJsonText(text: string): boolean {
  const trimmed = text.trim();
  if (!trimmed.startsWith("{") && !trimmed.startsWith("[")) {
    return false;
  }
  try {
    JSON.parse(trimmed);
    return true;
  } catch {
    return false;
  }
}

interface ToolCallCardProps {
  toolCall: ToolCall;
}

const STATUS_LABELS: Record<ToolCall["status"], string> = {
  pending_approval: "Awaiting approval",
  running: "Running",
  complete: "Done",
  denied: "Denied",
  error: "Failed",
  cancelled: "Cancelled",
};

const STATUS_PILL_CLASSES: Record<ToolCall["status"], string> = {
  pending_approval: "bg-[#FFF4E3] text-[#945200] ring-[#FF9500]/20",
  running: "bg-[#E8F1FF] text-[#0066D6] ring-[#007AFF]/20",
  complete: "bg-[#E7F8EC] text-[#187932] ring-[#34C759]/20",
  denied: "bg-[#FFF4E3] text-[#945200] ring-[#FF9500]/20",
  error: "bg-[#FFECEB] text-[#BF261E] ring-[#FF3B30]/20",
  cancelled: "bg-[#F2F4F8] text-[#5A6070] ring-black/[0.06]",
};

const STATUS_ICON_BG: Record<ToolCall["status"], string> = {
  pending_approval: "bg-[#FFF4E3] text-[#FF9500]",
  running: "bg-[#E8F1FF] text-[#007AFF]",
  complete: "bg-[#E7F8EC] text-[#34C759]",
  denied: "bg-[#FFF4E3] text-[#FF9500]",
  error: "bg-[#FFECEB] text-[#FF3B30]",
  cancelled: "bg-[#F2F4F8] text-[#848B9C]",
};

/**
 * Compact collapsible MCP tool call card. Auto-expands only while actively
 * running so finished/failed calls stay neat and scannable on a timeline rail.
 */
export function ToolCallCard({ toolCall }: ToolCallCardProps) {
  const shouldAutoExpand = toolCall.status === "running";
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
        return <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />;
      case "complete":
        return <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />;
      case "error":
        return <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />;
      case "denied":
      case "cancelled":
        return <Ban className="h-3.5 w-3.5" aria-hidden="true" />;
      default:
        return null;
    }
  };

  const errorPreview =
    !expanded && toolCall.status === "error" && toolCall.error_detail
      ? toolCall.error_detail.split("\n")[0]
      : null;

  return (
    <div className="max-w-2xl overflow-hidden rounded-[14px] bg-white shadow-[0_1px_2px_rgba(15,23,42,0.04)] ring-1 ring-black/[0.07] transition hover:ring-black/[0.12]">
      <button
        type="button"
        onClick={handleToggle}
        aria-expanded={expanded}
        className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-xs transition hover:bg-[#F6F8FB]"
      >
        <span
          className={`inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-lg ${STATUS_ICON_BG[toolCall.status]}`}
        >
          {renderStatusIcon()}
        </span>

        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            <code className="truncate font-mono text-[12px] font-semibold text-[#17181C]">
              {toolCall.tool_name}
            </code>
            <span className="truncate text-[11px] text-[#848B9C]">
              · {toolCall.server_name}
            </span>
          </div>
          {errorPreview && (
            <p className="mt-0.5 truncate text-[11px] text-[#BF261E]/85">
              {errorPreview}
            </p>
          )}
        </div>

        <span
          className={`shrink-0 rounded-full px-2 py-0.5 text-[10.5px] font-semibold ring-1 ${STATUS_PILL_CLASSES[toolCall.status]}`}
        >
          {STATUS_LABELS[toolCall.status]}
        </span>

        {expanded ? (
          <ChevronDown
            className="h-3.5 w-3.5 shrink-0 text-[#848B9C]"
            aria-hidden="true"
          />
        ) : (
          <ChevronRight
            className="h-3.5 w-3.5 shrink-0 text-[#848B9C]"
            aria-hidden="true"
          />
        )}
      </button>

      {expanded && (
        <div className="space-y-2.5 border-t border-black/[0.06] bg-[#F8FAFC] px-3.5 py-3 text-xs">
          <div>
            <div className="mb-1 text-[10px] font-semibold uppercase tracking-[0.05em] text-[#848B9C]">
              Arguments
            </div>
            <pre className="max-h-36 overflow-auto rounded-xl bg-white p-2.5 font-mono text-[11.5px] leading-relaxed text-[#17181C] ring-1 ring-black/[0.06]">
              {JSON.stringify(toolCall.arguments ?? {}, null, 2)}
            </pre>
          </div>

          {toolCall.result !== null && toolCall.result !== "" && (
            <div>
              <div className="mb-1 text-[10px] font-semibold uppercase tracking-[0.05em] text-[#848B9C]">
                Result
              </div>
              {isJsonText(toolCall.result) ? (
                <pre className="max-h-56 overflow-auto rounded-xl bg-white p-2.5 font-mono text-[11.5px] leading-relaxed text-[#17181C] ring-1 ring-black/[0.06] whitespace-pre-wrap break-words">
                  {toolCall.result}
                </pre>
              ) : (
                <div className="max-h-64 overflow-auto rounded-xl bg-white p-3 ring-1 ring-black/[0.06]">
                  <MarkdownContent content={toolCall.result} compact />
                </div>
              )}
            </div>
          )}

          {toolCall.error_detail && (
            <div>
              <div className="mb-1 text-[10px] font-semibold uppercase tracking-[0.05em] text-[#BF261E]">
                Error
              </div>
              <pre className="max-h-36 overflow-auto rounded-xl bg-[#FFECEB] p-2.5 font-mono text-[11.5px] leading-relaxed text-[#BF261E] ring-1 ring-[#FF3B30]/15 whitespace-pre-wrap break-words">
                {toolCall.error_detail}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
