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

/** Frosted translucent top bar inside the floating workspace sheet. */
export function ChatHeader({
  sidebarOpen,
  onToggleSidebar,
  activeThread,
  connectionStatus,
  config,
  usage,
}: ChatHeaderProps) {
  return (
    <header className="flex h-[54px] shrink-0 items-center justify-between gap-4 border-b border-black/[0.055] bg-white/85 px-4 backdrop-blur-xl">
      <div className="flex min-w-0 items-center gap-2.5">
        <button
          type="button"
          onClick={onToggleSidebar}
          aria-label={sidebarOpen ? "Collapse sidebar" : "Expand sidebar"}
          title={sidebarOpen ? "Collapse sidebar" : "Expand sidebar"}
          className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-[#5A6070] transition hover:bg-[#F2F4F8] hover:text-[#17181C]"
        >
          <PanelLeft className="h-[17px] w-[17px]" aria-hidden="true" />
        </button>

        <h1 className="truncate font-display text-[14.5px] font-semibold tracking-[-0.015em] text-[#17181C]">
          {activeThread ? activeThread.title : ""}
        </h1>
      </div>

      <div className="flex shrink-0 items-center gap-2">
        {connectionStatus === "connected" && activeThread && (
          <UsageBadge usage={usage} />
        )}

        {config && connectionStatus === "connected" && (
          <span
            title={`Provider: ${config.provider}`}
            className="hidden items-center rounded-full bg-[#E8F1FF] px-2.5 py-1 font-mono text-[11px] font-medium text-[#0066D6] sm:inline-flex"
          >
            {config.model}
          </span>
        )}

        <span
          title={
            connectionStatus === "connected" && config
              ? `Connected (${config.runtime_mode})`
              : connectionStatus === "error"
                ? "Offline"
                : "Connecting"
          }
          className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold ${
            connectionStatus === "connected"
              ? "bg-[#E7F8EC] text-[#187932]"
              : connectionStatus === "error"
                ? "bg-[#FFECEB] text-[#BF261E]"
                : "bg-[#F2F4F8] text-[#5A6070]"
          }`}
        >
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              connectionStatus === "connected"
                ? "bg-[#34C759]"
                : connectionStatus === "error"
                  ? "bg-[#FF3B30]"
                  : "animate-pulse bg-[#848B9C]"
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
