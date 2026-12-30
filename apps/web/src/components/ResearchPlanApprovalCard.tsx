import { Compass } from "lucide-react";
import type { PendingPlanApproval } from "../lib/api";
import { MarkdownContent } from "./MarkdownContent";

interface ResearchPlanApprovalCardProps {
  messageId: string;
  approval: PendingPlanApproval;
  submitting: boolean;
  onDecide: (
    messageId: string,
    approvalId: string,
    approved: boolean,
  ) => Promise<void>;
}

/**
 * Inline Deep Research plan preview allowing the user to start or cancel
 * before any web searches or page reads execute.
 */
export function ResearchPlanApprovalCard({
  messageId,
  approval,
  submitting,
  onDecide,
}: ResearchPlanApprovalCardProps) {
  return (
    <div className="mb-3 rounded-2xl bg-[#F4F8FF] p-4 ring-1 ring-[#007AFF]/20">
      <div className="mb-2.5 flex items-center gap-2 text-xs">
        <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-[#E8F1FF] text-[#007AFF]">
          <Compass className="h-3.5 w-3.5" aria-hidden="true" />
        </span>
        <span className="font-semibold text-[#0055B3]">
          Proposed research plan
        </span>
      </div>

      <div className="rounded-xl bg-white/95 px-3.5 py-2.5 text-[13.5px] leading-[1.6] text-[#17181C] ring-1 ring-black/[0.05]">
        <MarkdownContent content={approval.plan} />
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={submitting}
          onClick={() => void onDecide(messageId, approval.approvalId, true)}
          className="solace-gradient rounded-full px-4 py-1.5 text-xs font-semibold text-white shadow-[0_3px_10px_rgba(64,96,245,0.28)] transition hover:opacity-95 active:scale-[0.98] disabled:opacity-50"
        >
          {submitting ? "Starting..." : "Start research"}
        </button>

        <button
          type="button"
          disabled={submitting}
          onClick={() => void onDecide(messageId, approval.approvalId, false)}
          className="rounded-full px-3.5 py-1.5 text-xs font-medium text-[#5A6070] transition hover:bg-white hover:text-[#17181C] disabled:opacity-50"
        >
          Cancel
        </button>
      </div>
    </div>
  );
}
