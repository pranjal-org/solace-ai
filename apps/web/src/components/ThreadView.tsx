import {
  AlertCircle,
  Loader2,
  MessageSquare,
  Plus,
  RefreshCw,
  WifiOff,
} from "lucide-react";
import { API_BASE_URL, type Message, type Thread } from "../lib/api";
import { EmptyState } from "./EmptyState";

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
  onCreateThread: () => Promise<Thread | null>;
}

/**
 * Main workspace pane displaying offline/empty states and plain-text saved messages.
 * Streaming chat composer, Thinking blocks, Markdown, and cost UI arrive in M4–M5.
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
  onCreateThread,
}: ThreadViewProps) {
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

  if (!activeThread) {
    return (
      <main className="flex-1 bg-white">
        <EmptyState
          icon={<MessageSquare className="h-5 w-5" aria-hidden="true" />}
          title="Start a new conversation"
          description="Select a thread from the sidebar or create a new chat."
          action={
            <button
              type="button"
              disabled={creatingThread}
              onClick={() => void onCreateThread()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-stone-900 px-3.5 py-2 text-xs font-medium text-white hover:bg-stone-800 disabled:opacity-50"
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              {creatingThread ? "Creating..." : "New chat"}
            </button>
          }
        />
      </main>
    );
  }

  if (messagesLoading) {
    return (
      <main className="flex flex-1 items-center justify-center bg-white">
        <div className="flex items-center gap-2 text-sm text-stone-500">
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
          Loading messages...
        </div>
      </main>
    );
  }

  if (messagesError) {
    return (
      <main className="flex-1 bg-white">
        <EmptyState
          icon={
            <AlertCircle className="h-5 w-5 text-rose-500" aria-hidden="true" />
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
      </main>
    );
  }

  if (messages.length === 0) {
    return (
      <main className="flex-1 bg-white">
        <EmptyState
          icon={<MessageSquare className="h-5 w-5" aria-hidden="true" />}
          title="No messages yet"
          description="Live streaming chat composer arrives in M4."
        />
      </main>
    );
  }

  return (
    <main className="flex-1 overflow-y-auto bg-white">
      <div className="mx-auto flex w-full max-w-3xl flex-col gap-5 px-4 py-6 sm:px-6">
        {messages.map((message) => {
          const isUser = message.role === "user";
          return (
            <article
              key={message.id}
              className={`flex flex-col ${isUser ? "items-end" : "items-start"}`}
            >
              <div
                className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed whitespace-pre-wrap break-words ${
                  isUser
                    ? "bg-stone-900 text-stone-50"
                    : "border border-stone-200 bg-stone-50 text-stone-800"
                }`}
              >
                {message.content || (
                  <span className="italic text-stone-400">(empty message)</span>
                )}
              </div>

              {!isUser &&
                (message.status === "cancelled" ||
                  message.status === "error") && (
                  <span
                    className={`mt-1 text-[11px] font-medium ${
                      message.status === "error"
                        ? "text-rose-600"
                        : "text-amber-700"
                    }`}
                  >
                    {message.status === "error"
                      ? "Generation failed"
                      : "Generation stopped"}
                  </span>
                )}
            </article>
          );
        })}
      </div>
    </main>
  );
}
