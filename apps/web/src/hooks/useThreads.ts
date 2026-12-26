import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  type Thread,
  THREAD_TITLE_MAX_LENGTH,
  createThread,
  deleteThread,
  getThread,
  listThreads,
  modifyThread,
} from "../lib/api";

const SEARCH_DEBOUNCE_MS = 250;
const THREAD_QUERY_PARAM = "thread";

function readThreadIdFromUrl(): string | null {
  const value = new URLSearchParams(window.location.search).get(
    THREAD_QUERY_PARAM,
  );
  return value?.trim() || null;
}

function writeThreadIdToUrl(threadId: string | null): void {
  const url = new URL(window.location.href);
  if (threadId) {
    url.searchParams.set(THREAD_QUERY_PARAM, threadId);
  } else {
    url.searchParams.delete(THREAD_QUERY_PARAM);
  }
  window.history.replaceState(null, "", url.toString());
}

function toErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof Error && err.message.trim()) {
    return err.message;
  }
  return fallback;
}

/** Options accepted when creating a new thread. */
export interface CreateThreadOptions {
  /** Invoked synchronously before switching `activeThreadId` to the created thread. */
  onBeforeSelect?: (thread: Thread) => void;
}

/** Return shape of the `useThreads` sidebar state hook. */
export interface UseThreadsResult {
  threads: Thread[];
  activeThreadId: string | null;
  activeThread: Thread | null;
  searchQuery: string;
  loading: boolean;
  creating: boolean;
  error: string | null;
  mutationError: string | null;
  setSearchQuery: (value: string) => void;
  selectThread: (threadId: string | null) => void;
  createNewThread: (options?: CreateThreadOptions) => Promise<Thread | null>;
  renameThread: (threadId: string, title: string) => Promise<boolean>;
  removeThread: (threadId: string) => Promise<boolean>;
  applyAutoTitle: (threadId: string, title: string) => void;
  touchThread: (threadId: string) => void;
  refreshThreads: () => void;
  dismissMutationError: () => void;
}

/**
 * Manage sidebar thread listing, debounced search, URL-synced active thread
 * selection, and CRUD mutations backed by the FastAPI threads API.
 */
export function useThreads(enabled: boolean): UseThreadsResult {
  const [threads, setThreads] = useState<Thread[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<string | null>(() =>
    readThreadIdFromUrl(),
  );
  const [activeThreadFallback, setActiveThreadFallback] =
    useState<Thread | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [loading, setLoading] = useState(false);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [mutationError, setMutationError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);
  const hasLoadedOnceRef = useRef(false);

  // Sync active thread ID into `?thread=<id>` so page reloads preserve context.
  useEffect(() => {
    writeThreadIdToUrl(activeThreadId);
  }, [activeThreadId]);

  // Debounce search input before hitting `GET /api/threads?q=...`.
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQuery(searchQuery);
    }, SEARCH_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [searchQuery]);

  // Fetch threads whenever backend connectivity, debounced query, or reload changes.
  useEffect(() => {
    if (!enabled) {
      return;
    }

    const controller = new AbortController();
    setLoading(true);
    setError(null);

    listThreads({ q: debouncedQuery, signal: controller.signal })
      .then((response) => {
        setThreads(response.items);
        hasLoadedOnceRef.current = true;
      })
      .catch((err) => {
        if (controller.signal.aborted) {
          return;
        }
        setError(toErrorMessage(err, "Unable to load threads."));
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [enabled, debouncedQuery, reloadToken]);

  // Resolve active thread metadata when URL references a thread outside the current page/filter.
  useEffect(() => {
    if (!enabled || !activeThreadId) {
      setActiveThreadFallback(null);
      return;
    }

    const inList = threads.find((t) => t.id === activeThreadId);
    if (inList) {
      setActiveThreadFallback(inList);
      return;
    }

    // Avoid firing before the initial list resolves so common cases skip an extra request.
    if (!hasLoadedOnceRef.current && loading) {
      return;
    }

    const controller = new AbortController();
    getThread(activeThreadId, controller.signal)
      .then((thread) => {
        setActiveThreadFallback(thread);
      })
      .catch((err) => {
        if (controller.signal.aborted) {
          return;
        }
        if (err instanceof ApiError && err.status === 404) {
          setActiveThreadId(null);
          setActiveThreadFallback(null);
        }
      });

    return () => controller.abort();
  }, [enabled, activeThreadId, threads, loading]);

  const activeThread =
    (activeThreadId
      ? threads.find((t) => t.id === activeThreadId) ?? activeThreadFallback
      : null) ?? null;

  const selectThread = useCallback((threadId: string | null) => {
    setActiveThreadId(threadId);
    setMutationError(null);
  }, []);

  const createNewThread = useCallback(
    async (options?: CreateThreadOptions): Promise<Thread | null> => {
      setCreating(true);
      setMutationError(null);
      try {
        const created = await createThread();
        options?.onBeforeSelect?.(created);
        setThreads((prev) => [
          created,
          ...prev.filter((t) => t.id !== created.id),
        ]);
        setActiveThreadId(created.id);
        setActiveThreadFallback(created);
        return created;
      } catch (err) {
        setMutationError(toErrorMessage(err, "Unable to create thread."));
        return null;
      } finally {
        setCreating(false);
      }
    },
    [],
  );

  const renameThread = useCallback(
    async (threadId: string, title: string): Promise<boolean> => {
      const trimmed = title.trim();
      if (!trimmed || trimmed.length > THREAD_TITLE_MAX_LENGTH) {
        setMutationError(
          `Title must be between 1 and ${THREAD_TITLE_MAX_LENGTH} characters.`,
        );
        return false;
      }

      setMutationError(null);
      try {
        const updated = await modifyThread(threadId, trimmed);
        setThreads((prev) => [
          updated,
          ...prev.filter((t) => t.id !== updated.id),
        ]);
        if (activeThreadId === updated.id) {
          setActiveThreadFallback(updated);
        }
        return true;
      } catch (err) {
        setMutationError(toErrorMessage(err, "Unable to rename thread."));
        return false;
      }
    },
    [activeThreadId],
  );

  const removeThread = useCallback(
    async (threadId: string): Promise<boolean> => {
      setMutationError(null);
      try {
        await deleteThread(threadId);
        setThreads((prev) => prev.filter((t) => t.id !== threadId));
        if (activeThreadId === threadId) {
          setActiveThreadId(null);
          setActiveThreadFallback(null);
        }
        return true;
      } catch (err) {
        setMutationError(toErrorMessage(err, "Unable to delete thread."));
        return false;
      }
    },
    [activeThreadId],
  );

  const bumpThread = useCallback(
    (threadId: string, patch: Partial<Thread>) => {
      const now = new Date().toISOString();
      setThreads((prev) => {
        const existing = prev.find((t) => t.id === threadId);
        if (!existing) {
          return prev;
        }
        const updated: Thread = { ...existing, ...patch, updated_at: now };
        return [updated, ...prev.filter((t) => t.id !== threadId)];
      });
      setActiveThreadFallback((prev) =>
        prev && prev.id === threadId
          ? { ...prev, ...patch, updated_at: now }
          : prev,
      );
    },
    [],
  );

  const applyAutoTitle = useCallback(
    (threadId: string, title: string) => {
      bumpThread(threadId, { title, title_is_auto: true });
    },
    [bumpThread],
  );

  const touchThread = useCallback(
    (threadId: string) => {
      bumpThread(threadId, {});
    },
    [bumpThread],
  );

  const refreshThreads = useCallback(() => {
    setReloadToken((token) => token + 1);
  }, []);

  const dismissMutationError = useCallback(() => {
    setMutationError(null);
  }, []);

  return {
    threads,
    activeThreadId,
    activeThread,
    searchQuery,
    loading,
    creating,
    error,
    mutationError,
    setSearchQuery,
    selectThread,
    createNewThread,
    renameThread,
    removeThread,
    applyAutoTitle,
    touchThread,
    refreshThreads,
    dismissMutationError,
  };
}
