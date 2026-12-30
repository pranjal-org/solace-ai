import { AlertTriangle, Check, Copy } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type {
  Message,
  PendingPlanApproval,
  ToolApprovalDecision,
} from "../lib/api";
import { MarkdownContent } from "./MarkdownContent";
import { ResearchPlanApprovalCard } from "./ResearchPlanApprovalCard";
import { ThinkingBlock } from "./ThinkingBlock";
import { ToolApprovalCard } from "./ToolApprovalCard";
import { ToolCallCard } from "./ToolCallCard";

const COPY_FEEDBACK_MS = 1600;
const LIMIT_NOTICE_RE = /^\s*\[Stopped after reaching maximum tool call iterations\s*\((\d+)\)\.?\]\s*$/;

interface MessageBubbleProps {
  message: Message;
  modelName: string | null;
  isStreaming: boolean;
  errorDetail?: string;
  pendingApprovalsByToolCallId: Record<string, string>;
  pendingPlanApproval?: PendingPlanApproval;
  submittingApprovalId: string | null;
  onApproveToolCall: (
    toolCallId: string,
    approvalId: string,
    decision: ToolApprovalDecision,
  ) => Promise<void>;
  onRespondToPlanApproval: (
    messageId: string,
    approvalId: string,
    approved: boolean,
  ) => Promise<void>;
}

/** Compact gradient assistant emblem anchoring every AI turn. */
function AssistantAvatar() {
  return (
    <span
      aria-hidden="true"
      className="solace-gradient inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-[8px] text-white shadow-[0_2px_6px_rgba(64,96,245,0.28)]"
    >
      <svg viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="none">
        <path
          d="M12 3.2c2.3 4.8 4 6.5 8.8 8.8-4.8 2.3-6.5 4-8.8 8.8-2.3-4.8-4-6.5-8.8-8.8 4.8-2.3 6.5-4 8.8-8.8Z"
          fill="currentColor"
        />
      </svg>
    </span>
  );
}

/**
 * Renders user prompts as crisp iMessage-inspired blue gradient pills and
 * assistant responses with a subtle brand anchor, timeline tool rail,
 * styled limit notices, and hover-reveal Copy action.
 */
export function MessageBubble({
  message,
  modelName,
  isStreaming,
  errorDetail,
  pendingApprovalsByToolCallId,
  pendingPlanApproval,
  submittingApprovalId,
  onApproveToolCall,
  onRespondToPlanApproval,
}: MessageBubbleProps) {
  const [copied, setCopied] = useState(false);
  const resetTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (resetTimerRef.current !== null) {
        window.clearTimeout(resetTimerRef.current);
      }
    };
  }, []);

  const isUser = message.role === "user";

  if (isUser) {
    return (
      <article className="animate-fade-in-up flex flex-col items-end">
        <div className="user-bubble-gradient max-w-[78%] rounded-[20px] rounded-br-[6px] px-4 py-2.5 text-[14.5px] leading-[1.55] text-white whitespace-pre-wrap break-words">
          {message.content}
        </div>
      </article>
    );
  }

  const toolCalls = message.tool_calls ?? [];
  const hasToolCalls = toolCalls.length > 0;
  const hasThinking = Boolean(message.thinking);
  const hasContent = message.content.length > 0;
  const limitMatch = LIMIT_NOTICE_RE.exec(message.content);
  const showWaitingIndicator =
    isStreaming &&
    !hasThinking &&
    !hasToolCalls &&
    !hasContent &&
    !pendingPlanApproval;

  const handleCopy = async () => {
    if (!message.content) {
      return;
    }
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      if (resetTimerRef.current !== null) {
        window.clearTimeout(resetTimerRef.current);
      }
      resetTimerRef.current = window.setTimeout(() => {
        setCopied(false);
        resetTimerRef.current = null;
      }, COPY_FEEDBACK_MS);
    } catch {
      // Clipboard API may be unavailable in insecure/restricted contexts.
    }
  };

  return (
    <article className="group animate-fade-in-up flex items-start gap-3">
      <div className="mt-0.5">
        <AssistantAvatar />
      </div>

      <div className="min-w-0 flex-1">
        <div className="mb-1.5 flex items-center gap-2">
          <span className="font-display text-[13px] font-semibold tracking-[-0.01em] text-[#17181C]">
            solace-ai
          </span>
          {(message.model || modelName) && (
            <span className="font-mono text-[11px] text-[#848B9C]">
              {message.model || modelName}
            </span>
          )}
        </div>

        <div className="text-[14.5px] leading-[1.65] text-[#17181C]">
          {hasThinking && (
            <ThinkingBlock
              thinking={message.thinking ?? ""}
              isStreaming={isStreaming}
              hasContent={hasContent}
            />
          )}

          {pendingPlanApproval && (
            <ResearchPlanApprovalCard
              messageId={message.id}
              approval={pendingPlanApproval}
              submitting={
                submittingApprovalId === pendingPlanApproval.approvalId
              }
              onDecide={onRespondToPlanApproval}
            />
          )}

          {hasToolCalls && (
            <div className="relative mb-3 space-y-2">
              {toolCalls.length > 1 && (
                <div
                  aria-hidden="true"
                  className="absolute bottom-4 left-[18px] top-4 w-px bg-black/[0.08]"
                />
              )}
              {toolCalls.map((toolCall) => {
                const approvalId = pendingApprovalsByToolCallId[toolCall.id];
                if (toolCall.status === "pending_approval" && approvalId) {
                  return (
                    <div key={toolCall.id} className="relative z-10">
                      <ToolApprovalCard
                        toolCall={toolCall}
                        approvalId={approvalId}
                        submitting={submittingApprovalId === approvalId}
                        onDecide={onApproveToolCall}
                      />
                    </div>
                  );
                }
                return (
                  <div key={toolCall.id} className="relative z-10">
                    <ToolCallCard toolCall={toolCall} />
                  </div>
                );
              })}
            </div>
          )}

          {showWaitingIndicator ? (
            <div className="flex items-center gap-1.5 py-2">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-[#007AFF]/70" />
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-[#5E5CE6]/70 [animation-delay:160ms]" />
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-[#007AFF]/70 [animation-delay:320ms]" />
            </div>
          ) : limitMatch ? (
            <div className="inline-flex items-center gap-2 rounded-xl bg-[#FFF4E3] px-3 py-2 text-[12.5px] font-medium text-[#945200] ring-1 ring-[#FF9500]/25">
              <AlertTriangle
                className="h-3.5 w-3.5 shrink-0 text-[#FF9500]"
                aria-hidden="true"
              />
              <span>
                Stopped after reaching the maximum tool call limit (
                {limitMatch[1]} iterations).
              </span>
            </div>
          ) : hasContent ? (
            <div>
              <MarkdownContent content={message.content} />
              {isStreaming && (
                <span
                  aria-hidden="true"
                  className="ml-0.5 inline-block h-[15px] w-[2px] translate-y-[2px] animate-pulse rounded-full bg-[#007AFF]"
                />
              )}
            </div>
          ) : (
            !isStreaming &&
            !hasToolCalls &&
            message.status !== "cancelled" &&
            message.status !== "error" && (
              <span className="text-[14px] italic text-[#848B9C]">
                (empty message)
              </span>
            )
          )}
        </div>

        {!isStreaming && (
          <div className="mt-2 flex items-center gap-2">
            {hasContent && !limitMatch && (
              <button
                type="button"
                onClick={() => void handleCopy()}
                aria-label={copied ? "Copied response" : "Copy response"}
                title={copied ? "Copied" : "Copy response"}
                className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11.5px] font-medium text-[#848B9C] opacity-0 transition hover:bg-[#F2F4F8] hover:text-[#17181C] focus:opacity-100 group-hover:opacity-100 max-sm:opacity-100"
              >
                {copied ? (
                  <>
                    <Check
                      className="h-3.5 w-3.5 text-[#34C759]"
                      aria-hidden="true"
                    />
                    <span className="text-[#187932]">Copied</span>
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Copy</span>
                  </>
                )}
              </button>
            )}

            {(message.status === "cancelled" || message.status === "error") && (
              <span
                className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                  message.status === "error"
                    ? "bg-[#FFECEB] text-[#BF261E]"
                    : "bg-[#FFF4E3] text-[#945200]"
                }`}
              >
                {message.status === "error"
                  ? errorDetail || "Generation failed"
                  : "Generation stopped"}
              </span>
            )}
          </div>
        )}
      </div>
    </article>
  );
}
