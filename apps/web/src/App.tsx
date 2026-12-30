import { useCallback, useEffect, useState } from "react";
import { ChatHeader } from "./components/ChatHeader";
import { McpSettingsModal } from "./components/McpSettingsModal";
import { Sidebar } from "./components/Sidebar";
import { ThreadView } from "./components/ThreadView";
import { useChatStream } from "./hooks/useChatStream";
import { useMcpServers } from "./hooks/useMcpServers";
import { useThreadMessages } from "./hooks/useThreadMessages";
import { useThreads } from "./hooks/useThreads";
import { useThreadUsage } from "./hooks/useThreadUsage";
import { API_BASE_URL, type ConfigResponse, getConfig, getHealth } from "./lib/api";

type ConnectionState =
  | { status: "loading" }
  | { status: "connected"; config: ConfigResponse }
  | { status: "error"; message: string };

/** Root solace-ai workspace shell combining sidebar, header, MCP modal, and streaming thread view. */
export function App() {
  const [connection, setConnection] = useState<ConnectionState>({
    status: "loading",
  });
  const [connectionAttempt, setConnectionAttempt] = useState(0);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [mcpModalOpen, setMcpModalOpen] = useState(false);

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
  const mcpEnabled =
    connection.status === "connected" &&
    Boolean(connection.config.features.mcp);
  const mcpStdioEnabled =
    connection.status === "connected" &&
    Boolean(connection.config.features.mcp_stdio);
  const oauthCallbackUrl =
    connection.status === "connected" && connection.config.oauth_callback_url
      ? connection.config.oauth_callback_url
      : `${API_BASE_URL}/api/mcp/oauth/callback`;

  const threadsState = useThreads(isConnected);
  const messagesState = useThreadMessages(
    threadsState.activeThreadId,
    isConnected,
  );
  const usageState = useThreadUsage(threadsState.activeThreadId, isConnected);
  const mcpState = useMcpServers(mcpEnabled);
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
    onApprovalRuleSaved: mcpState.refresh,
  });

  const handleRetryConnection = useCallback(() => {
    setConnectionAttempt((attempt) => attempt + 1);
  }, []);

  const handleToggleSidebar = useCallback(() => {
    setSidebarOpen((open) => !open);
  }, []);

  return (
    <div className="app-shell-bg flex h-screen overflow-hidden text-[#17181C]">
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
        onCloseMobile={() => setSidebarOpen(false)}
        mcpEnabled={mcpEnabled}
        connectedToolCount={mcpState.connectedToolCount}
        onOpenMcpSettings={() => setMcpModalOpen(true)}
      />

      <div className="flex min-w-0 flex-1 flex-col md:p-2.5 md:pl-0">
        <div className="relative flex min-h-0 flex-1 flex-col overflow-hidden bg-white md:rounded-[20px] md:shadow-[0_1px_3px_rgba(15,23,42,0.05),0_12px_36px_rgba(15,23,42,0.055)] md:ring-1 md:ring-black/[0.06]">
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
            pendingApprovalsByToolCallId={streamState.pendingApprovalsByToolCallId}
            pendingPlanApprovalByMessageId={
              streamState.pendingPlanApprovalByMessageId
            }
            submittingApprovalId={streamState.submittingApprovalId}
            restoredDraft={streamState.restoredDraft}
            onSendMessage={streamState.sendMessage}
            onStopStream={streamState.stopStream}
            onApproveToolCall={streamState.approveToolCall}
            onRespondToPlanApproval={streamState.respondToPlanApproval}
            onDismissStreamError={streamState.dismissStreamError}
            onClearRestoredDraft={streamState.clearRestoredDraft}
            modelName={
              connection.status === "connected" ? connection.config.model : null
            }
            providerName={
              connection.status === "connected"
                ? connection.config.provider
                : null
            }
            deepResearchModelName={
              connection.status === "connected"
                ? (connection.config.deep_research_model ??
                  connection.config.model)
                : null
            }
            deepResearchProviderName={
              connection.status === "connected"
                ? (connection.config.deep_research_provider ??
                  connection.config.provider)
                : null
            }
          />
        </div>
      </div>

      {mcpEnabled && (
        <McpSettingsModal
          open={mcpModalOpen}
          onClose={() => setMcpModalOpen(false)}
          mcpStdioEnabled={mcpStdioEnabled}
          oauthCallbackUrl={oauthCallbackUrl}
          servers={mcpState.servers}
          rules={mcpState.rules}
          toolsByServerId={mcpState.toolsByServerId}
          loading={mcpState.loading}
          busyServerId={mcpState.busyServerId}
          error={mcpState.error}
          popupBlockedUrl={mcpState.popupBlockedUrl}
          onAddServer={mcpState.addServer}
          onEditServer={mcpState.editServer}
          onRemoveServer={mcpState.removeServer}
          onConnectServer={mcpState.connectServer}
          onDisconnectServer={mcpState.disconnectServer}
          onStartOAuthSignIn={mcpState.startOAuthSignIn}
          onLoadServerTools={mcpState.loadServerTools}
          onRevokeRule={mcpState.revokeRule}
          onDismissError={mcpState.dismissError}
          onDismissPopupBlockedUrl={mcpState.dismissPopupBlockedUrl}
        />
      )}
    </div>
  );
}
