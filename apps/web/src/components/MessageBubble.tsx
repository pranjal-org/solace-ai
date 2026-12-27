import type { Message, ToolApprovalDecision } from "../lib/api";
import { MarkdownContent } from "./MarkdownContent";
import { ThinkingBlock } from "./ThinkingBlock";
import { ToolApprovalCard } from "./ToolApprovalCard";
import { ToolCallCard } from "./ToolCallCard";

interface MessageBubbleProps {
  message: Message;
  isStreaming: boolean;
  errorDetail?: string;
  pendingApprovalsByToolCallId: Record<string, string>;
  submittingApprovalId: string | null;
  onApproveToolCall: (
    toolCallId: string,
    approvalId: string,
    decision: ToolApprovalDecision,
  ) => Promise<void>;
}

/**
 * Renders a single user or assistant chat message, including collapsible
 * Thinking output, inline MCP tool approvals, collapsible tool call cards,
 * Markdown content, live streaming indicator, and terminal status badges.
 */
export function MessageBubble({
  message,
  isStreaming,
  errorDetail,
  pendingApprovalsByToolCallId,
  submittingApprovalId,
  onApproveToolCall,
}: MessageBubbleProps) {
  const isUser = message.role === "user";

  if (isUser) {
    return (
      <article className="flex flex-col items-end">
        <div className="max-w-[85%] rounded-2xl bg-stone-900 px-4 py-2.5 text-sm leading-relaxed text-stone-50 whitespace-pre-wrap break-words">
          {message.content}
        </div>
      </article>
    );
  }

  const toolCalls = message.tool_calls ?? [];
  const hasToolCalls = toolCalls.length > 0;
  const hasThinking = Boolean(message.thinking);
  const hasContent = message.content.length > 0;
  const showWaitingIndicator =
    isStreaming && !hasThinking && !hasToolCalls && !hasContent;

  return (
    <article className="flex flex-col items-start">
      <div className="w-full max-w-[85%] rounded-2xl border border-stone-200 bg-stone-50 px-4 py-2.5 text-sm leading-relaxed text-stone-800">
        {hasThinking && (
          <ThinkingBlock
            thinking={message.thinking ?? ""}
            isStreaming={isStreaming}
            hasContent={hasContent}
          />
        )}

        {hasToolCalls && (
          <div className="mb-1">
            {toolCalls.map((toolCall) => {
              const approvalId = pendingApprovalsByToolCallId[toolCall.id];
              if (toolCall.status === "pending_approval" && approvalId) {
                return (
                  <ToolApprovalCard
                    key={toolCall.id}
                    toolCall={toolCall}
                    approvalId={approvalId}
                    submitting={submittingApprovalId === approvalId}
                    onDecide={onApproveToolCall}
                  />
                );
              }
              return <ToolCallCard key={toolCall.id} toolCall={toolCall} />;
            })}
          </div>
        )}

        {showWaitingIndicator ? (
          <div className="flex items-center gap-1.5 py-1 text-xs text-stone-500">
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-stone-400" />
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-stone-400 [animation-delay:150ms]" />
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-stone-400 [animation-delay:300ms]" />
          </div>
        ) : hasContent ? (
          <div>
            <MarkdownContent content={message.content} />
            {isStreaming && (
              <span
                aria-hidden="true"
                className="mt-1 inline-block h-3.5 w-1.5 animate-pulse rounded-xs bg-stone-400"
              />
            )}
          </div>
        ) : (
          !isStreaming &&
          !hasToolCalls &&
          message.status !== "cancelled" &&
          message.status !== "error" && (
            <span className="italic text-stone-400">(empty message)</span>
          )
        )}
      </div>

      {!isStreaming &&
        (message.status === "cancelled" || message.status === "error") && (
          <span
            className={`mt-1 text-[11px] font-medium ${
              message.status === "error" ? "text-rose-600" : "text-amber-700"
            }`}
          >
            {message.status === "error"
              ? errorDetail || "Generation failed"
              : "Generation stopped"}
          </span>
        )}
    </article>
  );
}
