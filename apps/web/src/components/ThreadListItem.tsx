import { Check, Pencil, Trash2, X } from "lucide-react";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { type Thread, THREAD_TITLE_MAX_LENGTH } from "../lib/api";

interface ThreadListItemProps {
  thread: Thread;
  active: boolean;
  onSelect: (threadId: string) => void;
  onRename: (threadId: string, title: string) => Promise<boolean>;
  onDelete: (threadId: string) => Promise<boolean>;
}

/**
 * Single sidebar thread row with crisp white active card + blue accent bar,
 * inline rename (`<= 50` chars), and two-step inline delete confirmation.
 */
export function ThreadListItem({
  thread,
  active,
  onSelect,
  onRename,
  onDelete,
}: ThreadListItemProps) {
  const [mode, setMode] = useState<"idle" | "editing" | "confirming-delete">(
    "idle",
  );
  const [draftTitle, setDraftTitle] = useState(thread.title);
  const [submitting, setSubmitting] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    setDraftTitle(thread.title);
  }, [thread.title]);

  useEffect(() => {
    if (mode === "editing") {
      inputRef.current?.focus();
      inputRef.current?.select();
    }
  }, [mode]);

  const trimmedDraft = draftTitle.trim();
  const isDraftValid =
    trimmedDraft.length > 0 && trimmedDraft.length <= THREAD_TITLE_MAX_LENGTH;

  async function handleSaveRename(event?: FormEvent) {
    event?.preventDefault();
    if (!isDraftValid || submitting) {
      return;
    }
    if (trimmedDraft === thread.title) {
      setMode("idle");
      return;
    }
    setSubmitting(true);
    const saved = await onRename(thread.id, trimmedDraft);
    setSubmitting(false);
    if (saved) {
      setMode("idle");
    }
  }

  async function handleConfirmDelete() {
    if (submitting) {
      return;
    }
    setSubmitting(true);
    const deleted = await onDelete(thread.id);
    setSubmitting(false);
    if (!deleted) {
      setMode("idle");
    }
  }

  if (mode === "editing") {
    return (
      <form
        onSubmit={(event) => void handleSaveRename(event)}
        className="flex items-center gap-1 rounded-[11px] bg-white px-2.5 py-1.5 shadow-xs ring-2 ring-[#007AFF]/35"
      >
        <input
          ref={inputRef}
          type="text"
          value={draftTitle}
          maxLength={THREAD_TITLE_MAX_LENGTH}
          disabled={submitting}
          aria-label="Rename thread"
          onChange={(event) => setDraftTitle(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Escape") {
              event.preventDefault();
              setDraftTitle(thread.title);
              setMode("idle");
            }
          }}
          onBlur={() => {
            if (!submitting) {
              setDraftTitle(thread.title);
              setMode("idle");
            }
          }}
          className="min-w-0 flex-1 bg-transparent text-[13px] text-[#17181C] focus:outline-none"
        />
        <button
          type="submit"
          disabled={!isDraftValid || submitting}
          onMouseDown={(event) => event.preventDefault()}
          aria-label="Save title"
          className="rounded-md p-1 text-[#007AFF] hover:bg-[#E8F1FF] disabled:text-black/25"
        >
          <Check className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
        <button
          type="button"
          disabled={submitting}
          onMouseDown={(event) => event.preventDefault()}
          onClick={() => {
            setDraftTitle(thread.title);
            setMode("idle");
          }}
          aria-label="Cancel rename"
          className="rounded-md p-1 text-[#5A6070] hover:bg-black/[0.05]"
        >
          <X className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </form>
    );
  }

  if (mode === "confirming-delete") {
    return (
      <div className="flex items-center justify-between gap-2 rounded-[11px] bg-[#FFECEB] px-2.5 py-1.5 text-xs ring-1 ring-[#FF3B30]/20">
        <span className="truncate font-medium text-[#BF261E]">Delete chat?</span>
        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            disabled={submitting}
            onClick={() => void handleConfirmDelete()}
            className="rounded-md bg-[#FF3B30] px-2 py-0.5 font-medium text-white transition hover:bg-[#E02E24] disabled:opacity-60"
          >
            Delete
          </button>
          <button
            type="button"
            disabled={submitting}
            onClick={() => setMode("idle")}
            className="rounded-md px-1.5 py-0.5 text-[#5A6070] transition hover:bg-white/80"
          >
            Cancel
          </button>
        </div>
      </div>
    );
  }

  return (
    <div
      className={`group relative flex items-center gap-1 rounded-[11px] px-2.5 py-[7px] transition-all duration-150 ${
        active
          ? "bg-white text-[#17181C] shadow-[0_1px_3px_rgba(15,23,42,0.06)] ring-1 ring-black/[0.05]"
          : "text-[#3B404E] hover:bg-white/60 hover:text-[#17181C]"
      }`}
    >
      {active && (
        <span
          aria-hidden="true"
          className="absolute left-1 top-1/2 h-4 w-[3px] -translate-y-1/2 rounded-full bg-[#007AFF]"
        />
      )}

      <button
        type="button"
        onClick={() => onSelect(thread.id)}
        title={thread.title}
        className={`min-w-0 flex-1 truncate text-left text-[13px] focus:outline-none ${
          active ? "pl-1.5 font-medium" : "font-normal"
        }`}
      >
        {thread.title}
      </button>

      <div
        className={`flex shrink-0 items-center gap-0.5 transition-opacity duration-150 ${
          active
            ? "opacity-75 hover:opacity-100"
            : "opacity-0 group-hover:opacity-100 group-focus-within:opacity-100"
        }`}
      >
        <button
          type="button"
          onClick={() => {
            setDraftTitle(thread.title);
            setMode("editing");
          }}
          aria-label={`Rename ${thread.title}`}
          title="Rename"
          className="rounded-md p-1 text-[#5A6070] transition hover:bg-black/[0.06] hover:text-[#17181C]"
        >
          <Pencil className="h-3 w-3" aria-hidden="true" />
        </button>
        <button
          type="button"
          onClick={() => setMode("confirming-delete")}
          aria-label={`Delete ${thread.title}`}
          title="Delete"
          className="rounded-md p-1 text-[#5A6070] transition hover:bg-[#FFECEB] hover:text-[#BF261E]"
        >
          <Trash2 className="h-3 w-3" aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}
