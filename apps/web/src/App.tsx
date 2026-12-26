import { useCallback, useEffect, useState } from "react";
import { ChatHeader } from "./components/ChatHeader";
import { Sidebar } from "./components/Sidebar";
import { ThreadView } from "./components/ThreadView";
import { useChatStream } from "./hooks/useChatStream";
import { useThreadMessages } from "./hooks/useThreadMessages";
import { useThreads } from "./hooks/useThreads";
import { useThreadUsage } from "./hooks/useThreadUsage";
import { type ConfigResponse, getConfig, getHealth } from "./lib/api";

type ConnectionState =
  | { status: "loading" }
  | { status: "connected"; config: ConfigResponse }
  | { status: "error"; message: string };

/** Root solace-ai workspace shell combining sidebar, header, and streaming thread view. */
export function App() {
  const [connection, setConnection] = useState<ConnectionState>({
    status: "loading",
  });
  const [connectionAttempt, setConnectionAttempt] = useState(0);
  const [sidebarOpen, setSidebarOpen] = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    setConnection({ status: "loading" });

    async function checkBackend() {
      try {
        await getHealth(controller.signal);
        const config = await getConfig(controller.signal);
        if (!controller.signal.aborted) {
          setConnection({ status: "connected", config });
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          setConnection({
            status: "error",
            message:
              err instanceof Error ? err.message : "Unable to reach backend.",
          });
        }
      }
    }

    void checkBackend();
    return () => controller.abort();
  }, [connectionAttempt]);

  const isConnected = connection.status === "connected";
  const threadsState = useThreads(isConnected);
  const messagesState = useThreadMessages(
    threadsState.activeThreadId,
    isConnected,
  );
  const usageState = useThreadUsage(
    threadsState.activeThreadId,
    isConnected,
  );
  const streamState = useChatStream({
    activeThreadId: threadsState.activeThreadId,
    connected: isConnected,
    createNewThread: threadsState.createNewThread,
    applyAutoTitle: threadsState.applyAutoTitle,
    touchThread: threadsState.touchThread,
    appendMessages: messagesState.appendMessages,
    updateMessage: messagesState.updateMessage,
    removeMessages: messagesState.removeMessages,
    skipNextFetchFor: messagesState.skipNextFetchFor,
    onUsageUpdated: usageState.refreshUsage,
  });

  const handleRetryConnection = useCallback(() => {
    setConnectionAttempt((attempt) => attempt + 1);
  }, []);

  const handleToggleSidebar = useCallback(() => {
    setSidebarOpen((open) => !open);
  }, []);

  return (
    <div className="flex h-screen overflow-hidden bg-white text-stone-900">
      <Sidebar
        open={sidebarOpen}
        connected={isConnected}
        threads={threadsState.threads}
        activeThreadId={threadsState.activeThreadId}
        searchQuery={threadsState.searchQuery}
        loading={threadsState.loading}
        creating={threadsState.creating}
        error={threadsState.error}
        mutationError={threadsState.mutationError}
        onSearchChange={threadsState.setSearchQuery}
        onSelectThread={threadsState.selectThread}
        onCreateThread={threadsState.createNewThread}
        onRenameThread={threadsState.renameThread}
        onDeleteThread={threadsState.removeThread}
        onRetry={threadsState.refreshThreads}
        onDismissMutationError={threadsState.dismissMutationError}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <ChatHeader
          sidebarOpen={sidebarOpen}
          onToggleSidebar={handleToggleSidebar}
          activeThread={threadsState.activeThread}
          connectionStatus={connection.status}
          config={connection.status === "connected" ? connection.config : null}
          usage={usageState.usage}
        />

        <ThreadView
          connectionStatus={connection.status}
          connectionError={
            connection.status === "error" ? connection.message : null
          }
          onRetryConnection={handleRetryConnection}
          activeThread={threadsState.activeThread}
          messages={messagesState.messages}
          messagesLoading={messagesState.loading}
          messagesError={messagesState.error}
          onRetryMessages={messagesState.refreshMessages}
          creatingThread={threadsState.creating}
          isStreaming={streamState.isStreaming}
          isStopping={streamState.isStopping}
          streamingMessageId={streamState.streamingMessageId}
          streamError={streamState.streamError}
          errorByMessageId={streamState.errorByMessageId}
          restoredDraft={streamState.restoredDraft}
          onSendMessage={streamState.sendMessage}
          onStopStream={streamState.stopStream}
          onDismissStreamError={streamState.dismissStreamError}
          onClearRestoredDraft={streamState.clearRestoredDraft}
        />
      </div>
    </div>
  );
}
