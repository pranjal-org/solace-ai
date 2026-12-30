import {
  AlertCircle,
  ArrowDown,
  Code2,
  Lightbulb,
  ListChecks,
  Loader2,
  RefreshCw,
  Sparkles,
  WifiOff,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import type { RestoredDraft } from "../hooks/useChatStream";
import {
  API_BASE_URL,
  type ChatMode,
  type Message,
  type PendingPlanApproval,
  type Thread,
  type ToolApprovalDecision,
} from "../lib/api";
import { ChatComposer } from "./ChatComposer";
import { EmptyState } from "./EmptyState";
import { MessageBubble } from "./MessageBubble";

const AUTO_SCROLL_THRESHOLD_PX = 80;

const STARTER_PROMPTS = [
  {
    icon: Sparkles,
    iconBg: "bg-[#E8F1FF] text-[#007AFF]",
    label: "Explain a concept",
    prompt:
      "Explain how Server-Sent Events differ from WebSockets in simple terms.",
  },
  {
    icon: Code2,
    iconBg: "bg-[#F0EEFF] text-[#5E5CE6]",
    label: "Write or refactor code",
    prompt:
      "Help me write a clean, well-typed utility function in TypeScript.",
  },
  {
    icon: ListChecks,
    iconBg: "bg-[#E7F8EC] text-[#187932]",
    label: "Draft a plan",
    prompt:
      "Help me break down a feature idea into clear, ordered implementation steps.",
  },
  {
    icon: Lightbulb,
    iconBg: "bg-[#FFF4E3] text-[#C96B00]",
    label: "Brainstorm ideas",
    prompt:
      "Give me 5 thoughtful ways to make a developer tool feel faster and calmer.",
  },
];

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
  pendingPlanApprovalByMessageId: Record<string, PendingPlanApproval>;
  submittingApprovalId: string | null;
  restoredDraft: RestoredDraft | null;
  onSendMessage: (content: string, mode?: ChatMode) => Promise<boolean>;
  onStopStream: () => Promise<void>;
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
  onDismissStreamError: () => void;
  onClearRestoredDraft: () => void;
  modelName: string | null;
  providerName?: string | null;
  deepResearchModelName?: string | null;
  deepResearchProviderName?: string | null;
}

/**
 * Main workspace pane inside the floating white sheet featuring an atmospheric
 * welcome hero, branded streamed messages, and elevated floating composer.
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
  pendingPlanApprovalByMessageId,
  submittingApprovalId,
  restoredDraft,
  onSendMessage,
  onStopStream,
  onApproveToolCall,
  onRespondToPlanApproval,
  onDismissStreamError,
  onClearRestoredDraft,
  modelName,
  providerName,
  deepResearchModelName,
  deepResearchProviderName,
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
    (content: string, mode?: ChatMode) => {
      shouldAutoScrollRef.current = true;
      setShowScrollToBottom(false);
      return onSendMessage(content, mode);
    },
    [onSendMessage],
  );

  if (connectionStatus === "loading") {
    return (
      <main className="flex flex-1 items-center justify-center bg-white">
        <div className="flex items-center gap-2 text-[13px] text-[#5A6070]">
          <Loader2
            className="h-4 w-4 animate-spin text-[#007AFF]"
            aria-hidden="true"
          />
          Connecting...
        </div>
      </main>
    );
  }

  if (connectionStatus === "error") {
    return (
      <main className="flex-1 bg-white">
        <EmptyState
          icon={<WifiOff className="h-5 w-5 text-[#FF3B30]" aria-hidden="true" />}
          title="Unable to reach backend"
          description={`${connectionError ?? "Check that the server is running."} (${API_BASE_URL})`}
          action={
            <button
              type="button"
              onClick={onRetryConnection}
              className="solace-gradient inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-[13px] font-medium text-white shadow-sm transition hover:opacity-95"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Retry connection
            </button>
          }
        />
      </main>
    );
  }

  const renderWelcomeHero = () => (
    <div className="hero-glow flex flex-1 flex-col items-center justify-center overflow-y-auto px-6 pb-10 pt-8">
      <div className="animate-fade-in-up flex w-full max-w-2xl flex-col items-center text-center">
        <div
          aria-hidden="true"
          className="solace-gradient mb-6 flex h-14 w-14 items-center justify-center rounded-[18px] text-white shadow-[0_12px_32px_rgba(64,96,245,0.28),inset_0_1px_0_rgba(255,255,255,0.3)]"
        >
          <svg viewBox="0 0 24 24" className="h-7 w-7" fill="none">
            <path
              d="M12 3.2c2.3 4.8 4 6.5 8.8 8.8-4.8 2.3-6.5 4-8.8 8.8-2.3-4.8-4-6.5-8.8-8.8 4.8-2.3 6.5-4 8.8-8.8Z"
              fill="currentColor"
            />
          </svg>
        </div>

        <h2 className="font-display text-[30px] font-semibold leading-tight tracking-[-0.03em] text-[#17181C] sm:text-[34px]">
          What are we building today?
        </h2>
        <p className="mt-2 max-w-md text-[14.5px] leading-relaxed text-[#5A6070]">
          Ask questions, explore repositories, or invoke connected MCP tools.
        </p>

        <div className="mt-8 grid w-full gap-3 sm:grid-cols-2">
          {STARTER_PROMPTS.map(({ icon: Icon, iconBg, label, prompt }) => (
            <button
              key={label}
              type="button"
              disabled={creatingThread || isStreaming}
              onClick={() => void handleSend(prompt)}
              className="group flex items-start gap-3 rounded-2xl bg-white/90 px-4 py-3.5 text-left shadow-[0_1px_2px_rgba(15,23,42,0.04)] ring-1 ring-black/[0.06] transition hover:-translate-y-[1px] hover:bg-white hover:shadow-[0_8px_24px_rgba(15,23,42,0.08)] hover:ring-[#007AFF]/25 disabled:opacity-50"
            >
              <span
                className={`mt-0.5 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl transition group-hover:scale-105 ${iconBg}`}
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
              </span>
              <span className="min-w-0">
                <span className="block text-[13.5px] font-semibold text-[#17181C]">
                  {label}
                </span>
                <span className="mt-0.5 line-clamp-2 block text-[12px] leading-snug text-[#5A6070]">
                  {prompt}
                </span>
              </span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );

  const renderContent = () => {
    if (!activeThread) {
      return renderWelcomeHero();
    }

    if (messagesLoading) {
      return (
        <div className="flex flex-1 items-center justify-center">
          <div className="flex items-center gap-2 text-[13px] text-[#5A6070]">
            <Loader2
              className="h-4 w-4 animate-spin text-[#007AFF]"
              aria-hidden="true"
            />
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
                className="h-5 w-5 text-[#FF3B30]"
                aria-hidden="true"
              />
            }
            title="Couldn't load messages"
            description={messagesError}
            action={
              <button
                type="button"
                onClick={onRetryMessages}
                className="rounded-full bg-[#F2F4F8] px-4 py-1.5 text-[13px] font-medium text-[#17181C] ring-1 ring-black/[0.06] transition hover:bg-[#E6EAF1]"
              >
                Retry
              </button>
            }
          />
        </div>
      );
    }

    if (messages.length === 0) {
      return renderWelcomeHero();
    }

    return (
      <div
        ref={scrollContainerRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto"
      >
        <div className="mx-auto flex w-full max-w-4xl flex-col gap-8 px-5 pb-12 pt-8 sm:px-8">
          {messages.map((message) => (
            <MessageBubble
              key={message.id}
              message={message}
              modelName={modelName}
              isStreaming={
                isStreaming &&
                message.role === "assistant" &&
                (message.id === streamingMessageId ||
                  message.status === "streaming")
              }
              errorDetail={errorByMessageId[message.id]}
              pendingApprovalsByToolCallId={pendingApprovalsByToolCallId}
              pendingPlanApproval={pendingPlanApprovalByMessageId[message.id]}
              submittingApprovalId={submittingApprovalId}
              onApproveToolCall={onApproveToolCall}
              onRespondToPlanApproval={onRespondToPlanApproval}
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
        <div className="pointer-events-none absolute inset-x-0 bottom-36 z-10 flex justify-center">
          <button
            type="button"
            onClick={handleScrollToBottom}
            aria-label="Scroll to bottom"
            className="pointer-events-auto inline-flex h-8 w-8 items-center justify-center rounded-full bg-white/95 text-[#17181C] shadow-[0_4px_16px_rgba(15,23,42,0.12)] ring-1 ring-black/[0.08] backdrop-blur-md transition hover:scale-105 hover:text-[#007AFF]"
          >
            <ArrowDown className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      )}

      <div className="relative shrink-0">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-x-0 -top-10 h-10 bg-gradient-to-t from-white via-white/80 to-transparent"
        />
        <ChatComposer
          disabled={creatingThread || Boolean(messagesError)}
          isStreaming={isStreaming}
          isStopping={isStopping}
          placeholder={
            activeThread ? "Message solace-ai..." : "Ask anything..."
          }
          error={streamError}
          restoredDraft={restoredDraft}
          onSend={handleSend}
          onStop={onStopStream}
          onDismissError={onDismissStreamError}
          onClearRestoredDraft={onClearRestoredDraft}
          modelName={modelName}
          providerName={providerName}
          deepResearchModelName={deepResearchModelName}
          deepResearchProviderName={deepResearchProviderName}
        />
      </div>
    </main>
  );
}
