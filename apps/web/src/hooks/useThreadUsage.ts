import { useCallback, useEffect, useState } from "react";
import { type ThreadUsageResponse, getThreadUsage } from "../lib/api";

/** Return shape of the `useThreadUsage` hook. */
export interface UseThreadUsageResult {
  usage: ThreadUsageResponse | null;
  loading: boolean;
  error: string | null;
  refreshUsage: () => void;
}

/**
 * Fetch and track full-thread token usage and estimated USD cost from
 * `GET /api/threads/{threadId}/usage`.
 */
export function useThreadUsage(
  threadId: string | null,
  enabled: boolean,
): UseThreadUsageResult {
  const [usage, setUsage] = useState<ThreadUsageResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    if (!enabled || !threadId) {
      setUsage(null);
      setLoading(false);
      setError(null);
      return;
    }

    const controller = new AbortController();
    setLoading(true);
    setError(null);

    getThreadUsage(threadId, controller.signal)
      .then((response) => {
        setUsage(response);
      })
      .catch((err) => {
        if (controller.signal.aborted) {
          return;
        }
        setError(
          err instanceof Error ? err.message : "Unable to load thread usage.",
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [threadId, enabled, reloadToken]);

  const refreshUsage = useCallback(() => {
    setReloadToken((token) => token + 1);
  }, []);

  return {
    usage,
    loading,
    error,
    refreshUsage,
  };
}
