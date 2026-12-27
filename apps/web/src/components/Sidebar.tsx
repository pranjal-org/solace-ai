import {
  AlertCircle,
  MessageSquarePlus,
  Plus,
  Wrench,
  X,
} from "lucide-react";
import { useMemo } from "react";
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
  onCloseMobile: () => void;
  mcpEnabled: boolean;
  connectedToolCount: number;
  onOpenMcpSettings: () => void;
}

interface ThreadGroup {
  label: string;
  items: Thread[];
}

/** Groups threads by calendar recency using `updated_at` (client-side, no API change). */
function groupThreadsByDate(threads: Thread[]): ThreadGroup[] {
  const now = new Date();
  const startOfToday = new Date(
    now.getFullYear(),
    now.getMonth(),
    now.getDate(),
  ).getTime();
  const startOfYesterday = startOfToday - 24 * 60 * 60 * 1000;
  const startOfLastWeek = startOfToday - 7 * 24 * 60 * 60 * 1000;

  const today: Thread[] = [];
  const yesterday: Thread[] = [];
  const lastWeek: Thread[] = [];
  const older: Thread[] = [];

  for (const thread of threads) {
    const timestamp = new Date(thread.updated_at).getTime();
    if (Number.isNaN(timestamp) || timestamp >= startOfToday) {
      today.push(thread);
    } else if (timestamp >= startOfYesterday) {
      yesterday.push(thread);
    } else if (timestamp >= startOfLastWeek) {
      lastWeek.push(thread);
    } else {
      older.push(thread);
    }
  }

  return [
    { label: "Today", items: today },
    { label: "Yesterday", items: yesterday },
    { label: "Previous 7 Days", items: lastWeek },
    { label: "Older", items: older },
  ].filter((group) => group.items.length > 0);
}

/** Minimal geometric Apple Intelligence–inspired solace brand mark. */
function SolaceMark() {
  return (
    <span
      aria-hidden="true"
      className="solace-gradient inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-[9px] text-white shadow-[0_3px_10px_rgba(64,96,245,0.32),inset_0_1px_0_rgba(255,255,255,0.3)]"
    >
      <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none">
        <path
          d="M12 3.2c2.3 4.8 4 6.5 8.8 8.8-4.8 2.3-6.5 4-8.8 8.8-2.3-4.8-4-6.5-8.8-8.8 4.8-2.3 6.5-4 8.8-8.8Z"
          fill="currentColor"
        />
      </svg>
    </span>
  );
}

/** Collapsible macOS-style left sidebar sitting on the tinted shell backdrop. */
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
  onCloseMobile,
  mcpEnabled,
  connectedToolCount,
  onOpenMcpSettings,
}: SidebarProps) {
  const isSearching = searchQuery.trim().length > 0;
  const groups = useMemo(() => groupThreadsByDate(threads), [threads]);

  return (
    <>
      {open && (
        <div
          aria-hidden="true"
          onClick={onCloseMobile}
          className="fixed inset-0 z-30 bg-black/20 backdrop-blur-[2px] md:hidden"
        />
      )}

      <aside
        aria-label="Threads sidebar"
        aria-hidden={!open}
        className={`fixed inset-y-0 left-0 z-40 flex h-full shrink-0 flex-col overflow-hidden bg-[#EEF1F6] transition-[width,transform,opacity] duration-250 ease-[cubic-bezier(0.22,1,0.36,1)] md:static md:z-auto md:bg-transparent ${
          open
            ? "w-[320px] translate-x-0 opacity-100"
            : "pointer-events-none w-[320px] -translate-x-full opacity-0 md:w-0 md:translate-x-0"
        }`}
      >
        <div className="flex w-[320px] flex-1 flex-col min-h-0">
          <div className="flex flex-col gap-3 px-3.5 pt-4 pb-2.5">
            <div className="flex items-center gap-2.5 px-0.5">
              <SolaceMark />
              <span className="font-display text-[16px] font-semibold tracking-[-0.025em] text-[#17181C]">
                solace-ai
              </span>
            </div>

            <button
              type="button"
              disabled={!connected || creating}
              onClick={() => void onCreateThread()}
              className="group inline-flex w-full items-center justify-center gap-2 rounded-[12px] bg-white px-3 py-2 text-[13px] font-medium text-[#17181C] shadow-[0_1px_2px_rgba(15,23,42,0.06),0_3px_10px_rgba(15,23,42,0.04)] ring-1 ring-black/[0.06] transition hover:text-[#007AFF] hover:shadow-[0_2px_6px_rgba(0,122,255,0.12)] hover:ring-[#007AFF]/25 active:scale-[0.985] disabled:cursor-not-allowed disabled:opacity-50"
            >
              <span className="inline-flex h-4.5 w-4.5 items-center justify-center rounded-full bg-[#E8F1FF] text-[#007AFF] transition group-hover:bg-[#007AFF] group-hover:text-white">
                <Plus className="h-3 w-3 stroke-[2.5]" aria-hidden="true" />
              </span>
              {creating ? "Creating..." : "New chat"}
            </button>

            <ThreadSearchInput
              value={searchQuery}
              onChange={onSearchChange}
              disabled={!connected}
            />
          </div>

          {mutationError && (
            <div className="mx-3.5 mb-2 flex items-start gap-2 rounded-xl bg-[#FFECEB] px-2.5 py-2 text-xs text-[#BF261E] ring-1 ring-[#FF3B30]/15">
              <AlertCircle
                className="mt-0.5 h-3.5 w-3.5 shrink-0"
                aria-hidden="true"
              />
              <span className="flex-1">{mutationError}</span>
              <button
                type="button"
                onClick={onDismissMutationError}
                aria-label="Dismiss error"
                className="rounded p-0.5 hover:bg-[#FF3B30]/10"
              >
                <X className="h-3 w-3" aria-hidden="true" />
              </button>
            </div>
          )}

          <div className="flex-1 overflow-y-auto px-3 pb-3 pt-1">
            {!connected ? (
              <EmptyState
                compact
                title="Offline"
                description="Connect to the backend to view your chats."
              />
            ) : error ? (
              <EmptyState
                compact
                icon={
                  <AlertCircle
                    className="h-4 w-4 text-[#FF3B30]"
                    aria-hidden="true"
                  />
                }
                title="Couldn't load chats"
                description={error}
                action={
                  <button
                    type="button"
                    onClick={onRetry}
                    className="rounded-lg bg-white px-3 py-1.5 text-xs font-medium text-[#17181C] shadow-xs ring-1 ring-black/[0.07] transition hover:bg-black/[0.02]"
                  >
                    Retry
                  </button>
                }
              />
            ) : loading && threads.length === 0 ? (
              <div className="space-y-2 px-1 py-2" aria-label="Loading chats">
                {[0, 1, 2, 3].map((idx) => (
                  <div
                    key={idx}
                    className="h-8 animate-pulse rounded-xl bg-white/60"
                  />
                ))}
              </div>
            ) : threads.length === 0 ? (
              <EmptyState
                compact
                icon={
                  <MessageSquarePlus className="h-4 w-4" aria-hidden="true" />
                }
                title={
                  isSearching
                    ? `No matches for "${searchQuery.trim()}"`
                    : "No chats yet"
                }
                description={
                  isSearching
                    ? "Try a different keyword or clear search."
                    : "Start a conversation to see it here."
                }
              />
            ) : (
              <nav aria-label="Thread list" className="space-y-4">
                {groups.map((group) => (
                  <section key={group.label}>
                    <h2 className="mb-1 px-2.5 text-[10.5px] font-semibold uppercase tracking-[0.05em] text-[#848B9C]">
                      {group.label}
                    </h2>
                    <ul className="space-y-0.5">
                      {group.items.map((thread) => (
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
                  </section>
                ))}
              </nav>
            )}
          </div>

          {mcpEnabled && connected && (
            <div className="px-3 pb-3 pt-1">
              <button
                type="button"
                onClick={onOpenMcpSettings}
                className="flex w-full items-center justify-between rounded-[14px] bg-white/75 px-3 py-2.5 text-[13px] font-medium text-[#17181C] shadow-[0_1px_2px_rgba(15,23,42,0.04)] ring-1 ring-black/[0.06] backdrop-blur-md transition hover:bg-white hover:shadow-[0_2px_8px_rgba(15,23,42,0.06)]"
              >
                <span className="inline-flex items-center gap-2.5">
                  <span className="inline-flex h-6 w-6 items-center justify-center rounded-lg bg-[#E8F1FF] text-[#007AFF]">
                    <Wrench className="h-3.5 w-3.5" aria-hidden="true" />
                  </span>
                  Tools &amp; MCP
                </span>
                {connectedToolCount > 0 ? (
                  <span className="inline-flex items-center gap-1 rounded-full bg-[#E7F8EC] px-2 py-0.5 font-mono text-[10px] font-semibold text-[#187932]">
                    <span className="h-1.5 w-1.5 rounded-full bg-[#34C759]" />
                    {connectedToolCount}
                  </span>
                ) : (
                  <span className="text-[11px] font-normal text-[#848B9C]">
                    Configure
                  </span>
                )}
              </button>
            </div>
          )}
        </div>
      </aside>
    </>
  );
}
