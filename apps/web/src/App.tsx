import { useCallback, useEffect, useState } from "react";
import { ChatHeader } from "./components/ChatHeader";
import { Sidebar } from "./components/Sidebar";
import { ThreadView } from "./components/ThreadView";
import { useThreadMessages } from "./hooks/useThreadMessages";
import { useThreads } from "./hooks/useThreads";
import { type ConfigResponse, getConfig, getHealth } from "./lib/api";

type ConnectionState =
  | { status: "loading" }
  | { status: "connected"; config: ConfigResponse }
  | { status: "error"; message: string };

/** Root solace-ai workspace shell combining sidebar, header, and active thread view. */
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
          onCreateThread={threadsState.createNewThread}
        />
      </div>
    </div>
  );
}
