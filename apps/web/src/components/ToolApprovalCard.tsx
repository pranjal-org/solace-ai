import { ShieldAlert } from "lucide-react";
import type { ToolApprovalDecision, ToolCall } from "../lib/api";

interface ToolApprovalCardProps {
  toolCall: ToolCall;
  approvalId: string;
  submitting: boolean;
  onDecide: (
    toolCallId: string,
    approvalId: string,
    decision: ToolApprovalDecision,
  ) => Promise<void>;
}

/**
 * Inline permission prompt rendered inside an assistant turn when an MCP tool
 * call requires user approval (`Allow once` / `Always allow` / `Deny`).
 */
export function ToolApprovalCard({
  toolCall,
  approvalId,
  submitting,
  onDecide,
}: ToolApprovalCardProps) {
  const formattedArgs = JSON.stringify(toolCall.arguments ?? {}, null, 2);

  return (
    <div className="mb-2.5 rounded-xl border border-amber-200 bg-amber-50/70 p-3">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <ShieldAlert
          className="h-4 w-4 shrink-0 text-amber-600"
          aria-hidden="true"
        />
        <span className="font-semibold text-amber-900">
          Permission required
        </span>
        <span className="rounded bg-white/80 px-1.5 py-0.5 text-[11px] font-medium text-stone-600 border border-amber-200/80">
          {toolCall.server_name}
        </span>
        <code className="rounded bg-amber-100/80 px-1.5 py-0.5 font-mono text-[11px] text-amber-950">
          {toolCall.tool_name}
        </code>
      </div>

      <pre className="mt-2 max-h-40 overflow-auto rounded-lg border border-amber-200/70 bg-white/90 p-2 font-mono text-[11px] leading-relaxed text-stone-700">
        {formattedArgs}
      </pre>

      <div className="mt-2.5 flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={submitting}
          onClick={() => void onDecide(toolCall.id, approvalId, "allow_once")}
          className="rounded-lg bg-stone-900 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-stone-700 disabled:opacity-50"
        >
          {submitting ? "Sending..." : "Allow once"}
        </button>

        <button
          type="button"
          disabled={submitting}
          title={`Always allow ${toolCall.tool_name} on ${toolCall.server_name}`}
          onClick={() => void onDecide(toolCall.id, approvalId, "always")}
          className="rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs font-medium text-stone-800 transition hover:bg-stone-100 disabled:opacity-50"
        >
          Always allow
        </button>

        <button
          type="button"
          disabled={submitting}
          onClick={() => void onDecide(toolCall.id, approvalId, "deny")}
          className="rounded-lg border border-transparent px-3 py-1.5 text-xs font-medium text-rose-700 transition hover:bg-rose-50 disabled:opacity-50"
        >
          Deny
        </button>
      </div>
    </div>
  );
}
