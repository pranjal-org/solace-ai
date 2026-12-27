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
    <div className="rounded-2xl bg-[#FFF4E5]/85 p-3.5 ring-1 ring-[#FF9500]/25">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <ShieldAlert
          className="h-4 w-4 shrink-0 text-[#FF9500]"
          aria-hidden="true"
        />
        <span className="font-semibold text-[#9A5700]">
          Permission required
        </span>
        <span className="rounded-md bg-white/90 px-1.5 py-0.5 text-[11px] font-medium text-[#6E6E73] ring-1 ring-[#FF9500]/20">
          {toolCall.server_name}
        </span>
        <code className="rounded-md bg-[#FF9500]/15 px-1.5 py-0.5 font-mono text-[11px] font-medium text-[#7A4400]">
          {toolCall.tool_name}
        </code>
      </div>

      <pre className="mt-2.5 max-h-40 overflow-auto rounded-xl bg-white/90 p-2.5 font-mono text-[11.5px] leading-relaxed text-[#1D1D1F] ring-1 ring-black/[0.05]">
        {formattedArgs}
      </pre>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={submitting}
          onClick={() => void onDecide(toolCall.id, approvalId, "allow_once")}
          className="rounded-full bg-[#007AFF] px-3.5 py-1.5 text-xs font-medium text-white shadow-xs transition hover:bg-[#0066D6] active:scale-[0.98] disabled:opacity-50"
        >
          {submitting ? "Sending..." : "Allow once"}
        </button>

        <button
          type="button"
          disabled={submitting}
          title={`Always allow ${toolCall.tool_name} on ${toolCall.server_name}`}
          onClick={() => void onDecide(toolCall.id, approvalId, "always")}
          className="rounded-full bg-white px-3.5 py-1.5 text-xs font-medium text-[#1D1D1F] shadow-xs ring-1 ring-black/[0.08] transition hover:bg-[#F5F5F7] disabled:opacity-50"
        >
          Always allow
        </button>

        <button
          type="button"
          disabled={submitting}
          onClick={() => void onDecide(toolCall.id, approvalId, "deny")}
          className="rounded-full px-3 py-1.5 text-xs font-medium text-[#C0261D] transition hover:bg-[#FFEBEA] disabled:opacity-50"
        >
          Deny
        </button>
      </div>
    </div>
  );
}
