import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, type Message, listThreadMessages } from "../lib/api";

/** Return shape of the `useThreadMessages` hook. */
export interface UseThreadMessagesResult {
  messages: Message[];
  loading: boolean;
  error: string | null;
  notFound: boolean;
  refreshMessages: () => void;
  appendMessages: (items: Message[]) => void;
  updateMessage: (
    messageId: string,
    updater: (message: Message) => Message,
  ) => void;
  removeMessages: (messageIds: string[]) => void;
  skipNextFetchFor: (threadId: string) => void;
}

/**
 * Fetch chronological messages for the currently selected thread and expose
 * targeted mutators for optimistic updates and live streaming deltas.
 * Automatically aborts in-flight requests when switching threads quickly.
 */
export function useThreadMessages(
  threadId: string | null,
  enabled: boolean,
): UseThreadMessagesResult {
  const [messages, setMessages] = useState<Message[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [reloadToken, setReloadToken] = useState(0);
  const skipNextFetchThreadIdRef = useRef<string | null>(null);

  useEffect(() => {
    if (!enabled || !threadId) {
      setMessages([]);
      setLoading(false);
      setError(null);
      setNotFound(false);
      return;
    }

    // Preserve optimistic messages when a thread is auto-created on first send.
    if (skipNextFetchThreadIdRef.current === threadId) {
      skipNextFetchThreadIdRef.current = null;
      setLoading(false);
      setError(null);
      setNotFound(false);
      return;
    }

    const controller = new AbortController();
    setLoading(true);
    setError(null);
    setNotFound(false);

    listThreadMessages(threadId, { signal: controller.signal })
      .then((response) => {
        setMessages(response.items);
      })
      .catch((err) => {
        if (controller.signal.aborted) {
          return;
        }
        if (err instanceof ApiError && err.status === 404) {
          setNotFound(true);
          setMessages([]);
          setError("This thread no longer exists.");
          return;
        }
        setError(
          err instanceof Error ? err.message : "Unable to load messages.",
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [threadId, enabled, reloadToken]);

  const refreshMessages = useCallback(() => {
    skipNextFetchThreadIdRef.current = null;
    setReloadToken((token) => token + 1);
  }, []);

  const appendMessages = useCallback((items: Message[]) => {
    setMessages((prev) => [...prev, ...items]);
  }, []);

  const updateMessage = useCallback(
    (messageId: string, updater: (message: Message) => Message) => {
      setMessages((prev) =>
        prev.map((message) =>
          message.id === messageId ? updater(message) : message,
        ),
      );
    },
    [],
  );

  const removeMessages = useCallback((messageIds: string[]) => {
    const idSet = new Set(messageIds);
    setMessages((prev) => prev.filter((message) => !idSet.has(message.id)));
  }, []);

  const skipNextFetchFor = useCallback((targetThreadId: string) => {
    skipNextFetchThreadIdRef.current = targetThreadId;
  }, []);

  return {
    messages,
    loading,
    error,
    notFound,
    refreshMessages,
    appendMessages,
    updateMessage,
    removeMessages,
    skipNextFetchFor,
  };
}
