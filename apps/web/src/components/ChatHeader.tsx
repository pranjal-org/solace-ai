import { PanelLeft } from "lucide-react";
import type { ConfigResponse, Thread, ThreadUsageResponse } from "../lib/api";
import { UsageBadge } from "./UsageBadge";

interface ChatHeaderProps {
  sidebarOpen: boolean;
  onToggleSidebar: () => void;
  activeThread: Thread | null;
  connectionStatus: "loading" | "connected" | "error";
  config: ConfigResponse | null;
  usage: ThreadUsageResponse | null;
}

/** Top workspace bar displaying sidebar toggle, active thread title, usage readout, and runtime metadata. */
export function ChatHeader({
  sidebarOpen,
  onToggleSidebar,
  activeThread,
  connectionStatus,
  config,
  usage,
}: ChatHeaderProps) {
  return (
    <header className="flex h-12 shrink-0 items-center justify-between gap-4 border-b border-stone-200 bg-white px-3">
      <div className="flex min-w-0 items-center gap-2">
        <button
          type="button"
          onClick={onToggleSidebar}
          aria-label={sidebarOpen ? "Collapse sidebar" : "Expand sidebar"}
          title={sidebarOpen ? "Collapse sidebar" : "Expand sidebar"}
          className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-stone-500 transition hover:bg-stone-100 hover:text-stone-900"
        >
          <PanelLeft className="h-4 w-4" aria-hidden="true" />
        </button>

        <h1 className="truncate text-sm font-medium text-stone-800">
          {activeThread ? activeThread.title : "solace-ai"}
        </h1>
      </div>

      <div className="flex shrink-0 items-center gap-2">
        {connectionStatus === "connected" && activeThread && (
          <UsageBadge usage={usage} />
        )}

        {config && connectionStatus === "connected" && (
          <span
            title={`Provider: ${config.provider}`}
            className="hidden rounded-md border border-stone-200 bg-stone-50 px-2 py-0.5 font-mono text-[11px] text-stone-600 sm:inline-block"
          >
            {config.model}
          </span>
        )}

        <span
          className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
            connectionStatus === "connected"
              ? "bg-emerald-50 text-emerald-700"
              : connectionStatus === "error"
                ? "bg-rose-50 text-rose-700"
                : "bg-stone-100 text-stone-600"
          }`}
        >
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              connectionStatus === "connected"
                ? "bg-emerald-500"
                : connectionStatus === "error"
                  ? "bg-rose-500"
                  : "bg-stone-400"
            }`}
          />
          {connectionStatus === "connected" && config
            ? config.runtime_mode
            : connectionStatus === "error"
              ? "Offline"
              : "Connecting"}
        </span>
      </div>
    </header>
  );
}
