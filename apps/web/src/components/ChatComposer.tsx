import { AlertCircle, ArrowUp, Square, X } from "lucide-react";
import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import type { RestoredDraft } from "../hooks/useChatStream";
import { MESSAGE_CONTENT_MAX_LENGTH } from "../lib/api";

const MAX_TEXTAREA_HEIGHT_PX = 192;
const CHAR_COUNTER_THRESHOLD = 4000;

interface ChatComposerProps {
  disabled: boolean;
  isStreaming: boolean;
  isStopping: boolean;
  placeholder?: string;
  error: string | null;
  restoredDraft: RestoredDraft | null;
  onSend: (content: string) => Promise<boolean>;
  onStop: () => Promise<void>;
  onDismissError: () => void;
  onClearRestoredDraft: () => void;
}

/**
 * Docked auto-growing chat composer supporting Enter-to-send, Shift+Enter
 * newlines, pre-stream draft restoration, and Stop control during streaming.
 */
export function ChatComposer({
  disabled,
  isStreaming,
  isStopping,
  placeholder = "Message solace-ai...",
  error,
  restoredDraft,
  onSend,
  onStop,
  onDismissError,
  onClearRestoredDraft,
}: ChatComposerProps) {
  const [draft, setDraft] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  // Restore user text when a pre-stream error rolls back an optimistic send.
  useEffect(() => {
    if (!restoredDraft) {
      return;
    }
    setDraft(restoredDraft.text);
    onClearRestoredDraft();
    textareaRef.current?.focus();
  }, [restoredDraft, onClearRestoredDraft]);

  // Auto-grow textarea up to MAX_TEXTAREA_HEIGHT_PX, then allow internal scroll.
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) {
      return;
    }
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, MAX_TEXTAREA_HEIGHT_PX)}px`;
  }, [draft]);

  const trimmedLength = draft.trim().length;
  const isOverLimit = draft.length > MESSAGE_CONTENT_MAX_LENGTH;
  const canSend =
    !disabled && !isStreaming && trimmedLength > 0 && !isOverLimit;

  const submit = () => {
    if (!canSend) {
      return;
    }
    const content = draft;
    setDraft("");
    void onSend(content);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.nativeEvent.isComposing) {
      return;
    }
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      submit();
    }
  };

  return (
    <div className="shrink-0 bg-white px-4 pb-4 pt-2 sm:px-6">
      <div className="mx-auto w-full max-w-3xl">
        {error && (
          <div
            role="alert"
            className="mb-2 flex items-start justify-between gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700"
          >
            <div className="flex items-start gap-2">
              <AlertCircle
                className="mt-0.5 h-3.5 w-3.5 shrink-0"
                aria-hidden="true"
              />
              <span className="break-words">{error}</span>
            </div>
            <button
              type="button"
              onClick={onDismissError}
              aria-label="Dismiss error"
              className="rounded p-0.5 text-rose-500 hover:bg-rose-100 hover:text-rose-700"
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
        )}

        <div className="flex items-end gap-2 rounded-2xl border border-stone-200 bg-stone-50 px-3 py-2 shadow-xs transition focus-within:border-stone-400 focus-within:bg-white">
          <textarea
            ref={textareaRef}
            rows={1}
            value={draft}
            disabled={disabled}
            maxLength={MESSAGE_CONTENT_MAX_LENGTH}
            placeholder={placeholder}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={handleKeyDown}
            aria-label="Message input"
            className="max-h-48 min-h-[24px] flex-1 resize-none bg-transparent py-1 text-sm leading-relaxed text-stone-900 placeholder:text-stone-400 focus:outline-none disabled:opacity-50"
          />

          {isStreaming ? (
            <button
              type="button"
              disabled={isStopping}
              onClick={() => void onStop()}
              aria-label="Stop generating"
              title="Stop generating"
              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-stone-900 text-white transition hover:bg-stone-700 disabled:opacity-50"
            >
              <Square className="h-3 w-3 fill-current" aria-hidden="true" />
            </button>
          ) : (
            <button
              type="button"
              disabled={!canSend}
              onClick={submit}
              aria-label="Send message"
              title="Send message"
              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-stone-900 text-white transition hover:bg-stone-700 disabled:bg-stone-200 disabled:text-stone-400"
            >
              <ArrowUp className="h-4 w-4" aria-hidden="true" />
            </button>
          )}
        </div>

        <div className="mt-1.5 flex items-center justify-center gap-3 text-[11px] text-stone-400">
          <span>Enter to send · Shift+Enter for newline</span>
          {draft.length >= CHAR_COUNTER_THRESHOLD && (
            <span
              className={`font-mono ${
                draft.length >= MESSAGE_CONTENT_MAX_LENGTH
                  ? "text-amber-600"
                  : "text-stone-500"
              }`}
            >
              {draft.length}/{MESSAGE_CONTENT_MAX_LENGTH}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
