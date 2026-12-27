import {
  AlertCircle,
  ArrowDown,
  Loader2,
  MessageSquare,
  RefreshCw,
  WifiOff,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import type { RestoredDraft } from "../hooks/useChatStream";
import {
  API_BASE_URL,
  type Message,
  type Thread,
  type ToolApprovalDecision,
} from "../lib/api";
import { ChatComposer } from "./ChatComposer";
import { EmptyState } from "./EmptyState";
import { MessageBubble } from "./MessageBubble";

const AUTO_SCROLL_THRESHOLD_PX = 80;

interface ThreadViewProps {
  connectionStatus: "loading" | "connected" | "error";
  connectionError: string | null;
  onRetryConnection: () => void;
  activeThread: Thread | null;
  messages: Message[];
  messagesLoading: boolean;
  messagesError: string | null;
  onRetryMessages: () => void;
  creatingThread: boolean;
  isStreaming: boolean;
  isStopping: boolean;
  streamingMessageId: string | null;
  streamError: string | null;
  errorByMessageId: Record<string, string>;
  pendingApprovalsByToolCallId: Record<string, string>;
  submittingApprovalId: string | null;
  restoredDraft: RestoredDraft | null;
  onSendMessage: (content: string) => Promise<boolean>;
  onStopStream: () => Promise<void>;
  onApproveToolCall: (
    toolCallId: string,
    approvalId: string,
    decision: ToolApprovalDecision,
  ) => Promise<void>;
  onDismissStreamError: () => void;
  onClearRestoredDraft: () => void;
}

/**
 * Main workspace pane displaying offline/empty states, streamed message history
 * with collapsible Thinking blocks, smart auto-scroll, and the docked composer.
 */
export function ThreadView({
  connectionStatus,
  connectionError,
  onRetryConnection,
  activeThread,
  messages,
  messagesLoading,
  messagesError,
  onRetryMessages,
  creatingThread,
  isStreaming,
  isStopping,
  streamingMessageId,
  streamError,
  errorByMessageId,
  pendingApprovalsByToolCallId,
  submittingApprovalId,
  restoredDraft,
  onSendMessage,
  onStopStream,
  onApproveToolCall,
  onDismissStreamError,
  onClearRestoredDraft,
}: ThreadViewProps) {
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const shouldAutoScrollRef = useRef(true);
  const [showScrollToBottom, setShowScrollToBottom] = useState(false);

  const activeThreadId = activeThread?.id ?? null;

  // Reset scroll pinning whenever the user switches threads.
  useEffect(() => {
    shouldAutoScrollRef.current = true;
    setShowScrollToBottom(false);
  }, [activeThreadId]);

  // Follow streamed deltas automatically unless the user has scrolled upward.
  useEffect(() => {
    const el = scrollContainerRef.current;
    if (!el || !shouldAutoScrollRef.current) {
      return;
    }
    el.scrollTop = el.scrollHeight;
  }, [messages, activeThreadId]);

  const handleScroll = useCallback(() => {
    const el = scrollContainerRef.current;
    if (!el) {
      return;
    }
    const distanceFromBottom =
      el.scrollHeight - el.scrollTop - el.clientHeight;
    const isNearBottom = distanceFromBottom <= AUTO_SCROLL_THRESHOLD_PX;
    shouldAutoScrollRef.current = isNearBottom;
    setShowScrollToBottom(!isNearBottom);
  }, []);

  const handleScrollToBottom = useCallback(() => {
    const el = scrollContainerRef.current;
    shouldAutoScrollRef.current = true;
    setShowScrollToBottom(false);
    el?.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
  }, []);

  const handleSend = useCallback(
    (content: string) => {
      shouldAutoScrollRef.current = true;
      setShowScrollToBottom(false);
      return onSendMessage(content);
    },
    [onSendMessage],
  );

  if (connectionStatus === "loading") {
    return (
      <main className="flex flex-1 items-center justify-center bg-white">
        <div className="flex items-center gap-2 text-sm text-stone-500">
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
          Connecting to backend...
        </div>
      </main>
    );
  }

  if (connectionStatus === "error") {
    return (
      <main className="flex-1 bg-white">
        <EmptyState
          icon={<WifiOff className="h-5 w-5 text-rose-500" aria-hidden="true" />}
          title="Unable to reach backend"
          description={`${connectionError ?? "Check that the server is running."} (${API_BASE_URL})`}
          action={
            <button
              type="button"
              onClick={onRetryConnection}
              className="inline-flex items-center gap-1.5 rounded-lg bg-stone-900 px-3.5 py-2 text-xs font-medium text-white hover:bg-stone-800"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Retry connection
            </button>
          }
        />
      </main>
    );
  }

  const renderContent = () => {
    if (!activeThread) {
      return (
        <div className="flex-1 overflow-y-auto">
          <EmptyState
            icon={<MessageSquare className="h-5 w-5" aria-hidden="true" />}
            title="Start a new conversation"
            description="Send a message below to begin, or select a thread from the sidebar."
          />
        </div>
      );
    }

    if (messagesLoading) {
      return (
        <div className="flex flex-1 items-center justify-center">
          <div className="flex items-center gap-2 text-sm text-stone-500">
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            Loading messages...
          </div>
        </div>
      );
    }

    if (messagesError) {
      return (
        <div className="flex-1 overflow-y-auto">
          <EmptyState
            icon={
              <AlertCircle
                className="h-5 w-5 text-rose-500"
                aria-hidden="true"
              />
            }
            title="Couldn't load messages"
            description={messagesError}
            action={
              <button
                type="button"
                onClick={onRetryMessages}
                className="rounded-lg border border-stone-200 bg-white px-3 py-1.5 text-xs font-medium text-stone-700 hover:bg-stone-100"
              >
                Retry
              </button>
            }
          />
        </div>
      );
    }

    if (messages.length === 0) {
      return (
        <div className="flex-1 overflow-y-auto">
          <EmptyState
            icon={<MessageSquare className="h-5 w-5" aria-hidden="true" />}
            title="No messages yet"
            description="Ask anything below to start the conversation."
          />
        </div>
      );
    }

    return (
      <div
        ref={scrollContainerRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto"
      >
        <div className="mx-auto flex w-full max-w-3xl flex-col gap-5 px-4 py-6 sm:px-6">
          {messages.map((message) => (
            <MessageBubble
              key={message.id}
              message={message}
              isStreaming={
                isStreaming &&
                message.role === "assistant" &&
                (message.id === streamingMessageId ||
                  message.status === "streaming")
              }
              errorDetail={errorByMessageId[message.id]}
              pendingApprovalsByToolCallId={pendingApprovalsByToolCallId}
              submittingApprovalId={submittingApprovalId}
              onApproveToolCall={onApproveToolCall}
            />
          ))}
        </div>
      </div>
    );
  };

  return (
    <main className="relative flex min-h-0 flex-1 flex-col bg-white">
      {renderContent()}

      {showScrollToBottom && messages.length > 0 && (
        <div className="pointer-events-none absolute inset-x-0 bottom-24 flex justify-center">
          <button
            type="button"
            onClick={handleScrollToBottom}
            aria-label="Scroll to bottom"
            className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-stone-200 bg-white px-3 py-1.5 text-xs font-medium text-stone-700 shadow-sm transition hover:bg-stone-50"
          >
            <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
            Scroll to bottom
          </button>
        </div>
      )}

      <ChatComposer
        disabled={creatingThread || Boolean(messagesError)}
        isStreaming={isStreaming}
        isStopping={isStopping}
        placeholder={
          activeThread ? "Message solace-ai..." : "Start a new chat..."
        }
        error={streamError}
        restoredDraft={restoredDraft}
        onSend={handleSend}
        onStop={onStopStream}
        onDismissError={onDismissStreamError}
        onClearRestoredDraft={onClearRestoredDraft}
      />
    </main>
  );
}
