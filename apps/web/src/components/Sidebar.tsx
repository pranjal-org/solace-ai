import { AlertCircle, MessageSquarePlus, Plus, Wrench, X } from "lucide-react";
import type { Thread } from "../lib/api";
import { EmptyState } from "./EmptyState";
import { ThreadListItem } from "./ThreadListItem";
import { ThreadSearchInput } from "./ThreadSearchInput";

interface SidebarProps {
  open: boolean;
  connected: boolean;
  threads: Thread[];
  activeThreadId: string | null;
  searchQuery: string;
  loading: boolean;
  creating: boolean;
  error: string | null;
  mutationError: string | null;
  onSearchChange: (value: string) => void;
  onSelectThread: (threadId: string) => void;
  onCreateThread: () => Promise<Thread | null>;
  onRenameThread: (threadId: string, title: string) => Promise<boolean>;
  onDeleteThread: (threadId: string) => Promise<boolean>;
  onRetry: () => void;
  onDismissMutationError: () => void;
  mcpEnabled: boolean;
  connectedToolCount: number;
  onOpenMcpSettings: () => void;
}

/** Collapsible left workspace sidebar containing thread search, creation, and management. */
export function Sidebar({
  open,
  connected,
  threads,
  activeThreadId,
  searchQuery,
  loading,
  creating,
  error,
  mutationError,
  onSearchChange,
  onSelectThread,
  onCreateThread,
  onRenameThread,
  onDeleteThread,
  onRetry,
  onDismissMutationError,
  mcpEnabled,
  connectedToolCount,
  onOpenMcpSettings,
}: SidebarProps) {
  if (!open) {
    return null;
  }

  const isSearching = searchQuery.trim().length > 0;

  return (
    <aside
      aria-label="Threads sidebar"
      className="flex h-full w-[260px] shrink-0 flex-col border-r border-stone-200 bg-stone-50"
    >
      <div className="flex flex-col gap-2.5 border-b border-stone-200/80 p-3">
        <div className="flex items-center justify-between">
          <span className="text-sm font-semibold tracking-tight text-stone-900">
            solace-ai
          </span>
        </div>

        <button
          type="button"
          disabled={!connected || creating}
          onClick={() => void onCreateThread()}
          className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-stone-900 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-stone-800 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <Plus className="h-3.5 w-3.5" aria-hidden="true" />
          {creating ? "Creating..." : "New chat"}
        </button>

        <ThreadSearchInput
          value={searchQuery}
          onChange={onSearchChange}
          disabled={!connected}
        />
      </div>

      {mutationError && (
        <div className="mx-3 mt-2 flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-2 text-xs text-rose-700">
          <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span className="flex-1">{mutationError}</span>
          <button
            type="button"
            onClick={onDismissMutationError}
            aria-label="Dismiss error"
            className="rounded p-0.5 hover:bg-rose-100"
          >
            <X className="h-3 w-3" aria-hidden="true" />
          </button>
        </div>
      )}

      <div className="flex-1 overflow-y-auto px-2 py-2">
        {!connected ? (
          <EmptyState
            compact
            title="Offline"
            description="Connect to the backend to view your chats."
          />
        ) : error ? (
          <EmptyState
            compact
            icon={<AlertCircle className="h-4 w-4 text-rose-500" aria-hidden="true" />}
            title="Couldn't load chats"
            description={error}
            action={
              <button
                type="button"
                onClick={onRetry}
                className="rounded-lg border border-stone-200 bg-white px-2.5 py-1 text-xs font-medium text-stone-700 hover:bg-stone-100"
              >
                Retry
              </button>
            }
          />
        ) : loading && threads.length === 0 ? (
          <div className="space-y-1.5 px-1 py-1" aria-label="Loading chats">
            {[0, 1, 2, 3].map((idx) => (
              <div
                key={idx}
                className="h-7 animate-pulse rounded-lg bg-stone-200/70"
              />
            ))}
          </div>
        ) : threads.length === 0 ? (
          <EmptyState
            compact
            icon={
              <MessageSquarePlus className="h-4 w-4" aria-hidden="true" />
            }
            title={isSearching ? `No matches for "${searchQuery.trim()}"` : "No chats yet"}
            description={
              isSearching
                ? "Try a different keyword or clear search."
                : "Create your first thread to get started."
            }
            action={
              !isSearching ? (
                <button
                  type="button"
                  disabled={creating}
                  onClick={() => void onCreateThread()}
                  className="rounded-lg border border-stone-200 bg-white px-2.5 py-1 text-xs font-medium text-stone-700 hover:bg-stone-100"
                >
                  New chat
                </button>
              ) : undefined
            }
          />
        ) : (
          <ul className="space-y-0.5" aria-label="Thread list">
            {threads.map((thread) => (
              <li key={thread.id}>
                <ThreadListItem
                  thread={thread}
                  active={thread.id === activeThreadId}
                  onSelect={onSelectThread}
                  onRename={onRenameThread}
                  onDelete={onDeleteThread}
                />
              </li>
            ))}
          </ul>
        )}
      </div>

      {mcpEnabled && connected && (
        <div className="border-t border-stone-200/80 p-2">
          <button
            type="button"
            onClick={onOpenMcpSettings}
            className="flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-xs font-medium text-stone-700 transition hover:bg-stone-200/60 hover:text-stone-900"
          >
            <span className="inline-flex items-center gap-2">
              <Wrench className="h-3.5 w-3.5 text-stone-500" aria-hidden="true" />
              Tools / MCP
            </span>
            {connectedToolCount > 0 && (
              <span className="rounded-full bg-emerald-50 px-2 py-0.5 font-mono text-[10px] font-medium text-emerald-700">
                {connectedToolCount}
              </span>
            )}
          </button>
        </div>
      )}
    </aside>
  );
}
