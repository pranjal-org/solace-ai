import { AlertCircle, ArrowUp, Compass, Square, X } from "lucide-react";
import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import type { RestoredDraft } from "../hooks/useChatStream";
import { type ChatMode, MESSAGE_CONTENT_MAX_LENGTH } from "../lib/api";

const MAX_TEXTAREA_HEIGHT_PX = 200;
const CHAR_COUNTER_THRESHOLD = 4000;

interface ChatComposerProps {
  disabled: boolean;
  isStreaming: boolean;
  isStopping: boolean;
  placeholder?: string;
  error: string | null;
  restoredDraft: RestoredDraft | null;
  onSend: (content: string, mode?: ChatMode) => Promise<boolean>;
  onStop: () => Promise<void>;
  onDismissError: () => void;
  onClearRestoredDraft: () => void;
  modelName?: string | null;
  providerName?: string | null;
  deepResearchModelName?: string | null;
  deepResearchProviderName?: string | null;
}

/**
 * Floating elevated chat composer with subtle Apple-Intelligence focus glow
 * and gradient Send button.
 */
export function ChatComposer({
  disabled,
  isStreaming,
  isStopping,
  placeholder = "Ask anything...",
  error,
  restoredDraft,
  onSend,
  onStop,
  onDismissError,
  onClearRestoredDraft,
  modelName,
  providerName,
  deepResearchModelName,
  deepResearchProviderName,
}: ChatComposerProps) {
  const [draft, setDraft] = useState("");
  const [deepResearch, setDeepResearch] = useState(false);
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
  const activeModel = deepResearch
    ? (deepResearchModelName ?? modelName ?? null)
    : (modelName ?? null);
  const activeProvider = deepResearch
    ? (deepResearchProviderName ?? providerName ?? null)
    : (providerName ?? null);

  const submit = () => {
    if (!canSend) {
      return;
    }
    const content = draft;
    const mode: ChatMode = deepResearch ? "deep_research" : "chat";
    setDraft("");
    setDeepResearch(false);
    void onSend(content, mode);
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
    <div className="bg-white px-4 pb-4 pt-1 sm:px-8">
      <div className="mx-auto w-full max-w-4xl">
        {error && (
          <div
            role="alert"
            className="animate-fade-in-up mb-2.5 flex items-start justify-between gap-2 rounded-2xl bg-[#FFECEB] px-3.5 py-2.5 text-xs text-[#BF261E] ring-1 ring-[#FF3B30]/15"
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
              className="rounded-md p-0.5 text-[#BF261E]/80 hover:bg-[#FF3B30]/10 hover:text-[#BF261E]"
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
        )}

        <div className="rounded-[22px] bg-[#F8FAFC] px-4 pb-2.5 pt-3 shadow-[0_1px_2px_rgba(15,23,42,0.04),0_10px_28px_rgba(15,23,42,0.055)] ring-1 ring-black/[0.08] transition-all duration-200 focus-within:bg-white focus-within:shadow-[0_0_0_3.5px_rgba(0,122,255,0.14),0_12px_32px_rgba(64,96,245,0.10)] focus-within:ring-[#007AFF]/50">
          <textarea
            ref={textareaRef}
            rows={1}
            value={draft}
            disabled={disabled}
            maxLength={MESSAGE_CONTENT_MAX_LENGTH}
            placeholder={
              deepResearch
                ? "Ask a question to research across the web..."
                : placeholder
            }
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={handleKeyDown}
            aria-label="Message input"
            className="max-h-[200px] min-h-[26px] w-full resize-none bg-transparent text-[14.5px] leading-[1.55] text-[#17181C] placeholder:text-[#848B9C] focus:outline-none disabled:opacity-50"
          />

          <div className="mt-2.5 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={disabled || isStreaming}
                aria-pressed={deepResearch}
                onClick={() => setDeepResearch((prev) => !prev)}
                title="Plan queries, search & read web pages, and write a cited report"
                className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[12px] font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${
                  deepResearch
                    ? "bg-[#E8F1FF] text-[#0066D6] ring-1 ring-[#007AFF]/35"
                    : "bg-white/70 text-[#5A6070] ring-1 ring-black/[0.06] hover:bg-white hover:text-[#17181C]"
                }`}
              >
                <Compass className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Deep Research</span>
              </button>

              {draft.length >= CHAR_COUNTER_THRESHOLD && (
                <span
                  className={`font-mono text-[11px] ${
                    draft.length >= MESSAGE_CONTENT_MAX_LENGTH
                      ? "text-[#945200]"
                      : "text-[#848B9C]"
                  }`}
                >
                  {draft.length}/{MESSAGE_CONTENT_MAX_LENGTH}
                </span>
              )}
            </div>

            <div className="flex items-center gap-2">
              {activeModel && (
                <span
                  title={
                    activeProvider ? `Provider: ${activeProvider}` : activeModel
                  }
                  className="hidden max-w-[220px] truncate rounded-full bg-white/75 px-2.5 py-1 font-mono text-[11px] font-medium text-[#5A6070] ring-1 ring-black/[0.06] sm:inline-flex"
                >
                  {activeModel}
                </span>
              )}

              {isStreaming ? (
                <button
                  type="button"
                  disabled={isStopping}
                  onClick={() => void onStop()}
                  aria-label="Stop generating"
                  title="Stop generating"
                  className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#17181C] text-white shadow-sm transition hover:bg-black/80 active:scale-95 disabled:opacity-50"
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
                  className={`inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full transition active:scale-95 ${
                    canSend
                      ? "solace-gradient text-white shadow-[0_3px_10px_rgba(64,96,245,0.3)] hover:opacity-95"
                      : "bg-[#E2E6EE] text-[#848B9C]"
                  }`}
                >
                  <ArrowUp className="h-4 w-4 stroke-[2.25]" aria-hidden="true" />
                </button>
              )}
            </div>
          </div>
        </div>

        <p className="mt-2 text-center text-[11px] text-[#848B9C]">
          Return to send · Shift + Return for newline
        </p>
      </div>
    </div>
  );
}
