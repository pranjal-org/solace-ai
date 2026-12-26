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
          className={`flex items-center justify-center rounded-2xl bg-stone-100 text-stone-500 ${
            compact ? "mb-2.5 h-9 w-9" : "mb-4 h-12 w-12"
          }`}
        >
          {icon}
        </div>
      )}
      <h2
        className={`font-medium text-stone-800 ${
          compact ? "text-xs" : "text-base"
        }`}
      >
        {title}
      </h2>
      {description && (
        <p
          className={`mt-1 max-w-sm text-stone-500 ${
            compact ? "text-xs" : "text-sm"
          }`}
        >
          {description}
        </p>
      )}
      {action && <div className={compact ? "mt-3" : "mt-5"}>{action}</div>}
    </div>
  );
}
