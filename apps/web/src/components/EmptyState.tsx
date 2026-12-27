import type { ReactNode } from "react";

interface EmptyStateProps {
  icon?: ReactNode;
  title: string;
  description?: string;
  action?: ReactNode;
  compact?: boolean;
}

/** Reusable centered empty, offline, or error placeholder block. */
export function EmptyState({
  icon,
  title,
  description,
  action,
  compact = false,
}: EmptyStateProps) {
  return (
    <div
      className={`flex flex-col items-center justify-center text-center ${
        compact ? "px-3 py-8" : "h-full px-6 py-16"
      }`}
    >
      {icon && (
        <div
          className={`flex items-center justify-center bg-[#F5F5F7] text-[#6E6E73] ring-1 ring-black/[0.04] ${
            compact
              ? "mb-2.5 h-9 w-9 rounded-xl"
              : "mb-4 h-12 w-12 rounded-2xl"
          }`}
        >
          {icon}
        </div>
      )}
      <h2
        className={`font-display font-medium tracking-[-0.015em] text-[#1D1D1F] ${
          compact ? "text-[13px]" : "text-[17px]"
        }`}
      >
        {title}
      </h2>
      {description && (
        <p
          className={`mt-1 max-w-sm leading-relaxed text-[#6E6E73] ${
            compact ? "text-xs" : "text-[14px]"
          }`}
        >
          {description}
        </p>
      )}
      {action && <div className={compact ? "mt-3" : "mt-5"}>{action}</div>}
    </div>
  );
}
