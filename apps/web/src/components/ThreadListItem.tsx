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
 * Single sidebar thread row supporting selection, inline rename (`<= 50` chars),
 * and two-step inline delete confirmation.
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
        className="flex items-center gap-1 rounded-lg border border-stone-300 bg-white px-2 py-1 shadow-xs"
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
          className="min-w-0 flex-1 bg-transparent text-xs text-stone-900 focus:outline-none"
        />
        <button
          type="submit"
          disabled={!isDraftValid || submitting}
          onMouseDown={(event) => event.preventDefault()}
          aria-label="Save title"
          className="rounded p-1 text-emerald-700 hover:bg-emerald-50 disabled:text-stone-300"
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
          className="rounded p-1 text-stone-500 hover:bg-stone-100"
        >
          <X className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </form>
    );
  }

  if (mode === "confirming-delete") {
    return (
      <div className="flex items-center justify-between gap-2 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-xs">
        <span className="truncate font-medium text-rose-800">Delete chat?</span>
        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            disabled={submitting}
            onClick={() => void handleConfirmDelete()}
            className="rounded bg-rose-600 px-2 py-0.5 font-medium text-white hover:bg-rose-700 disabled:opacity-60"
          >
            Delete
          </button>
          <button
            type="button"
            disabled={submitting}
            onClick={() => setMode("idle")}
            className="rounded px-1.5 py-0.5 text-stone-600 hover:bg-white"
          >
            Cancel
          </button>
        </div>
      </div>
    );
  }

  return (
    <div
      className={`group flex items-center gap-1 rounded-lg px-2 py-1.5 transition ${
        active
          ? "bg-stone-200/80 text-stone-950"
          : "text-stone-700 hover:bg-stone-200/50 hover:text-stone-900"
      }`}
    >
      <button
        type="button"
        onClick={() => onSelect(thread.id)}
        title={thread.title}
        className="min-w-0 flex-1 truncate text-left text-xs font-medium focus:outline-none"
      >
        {thread.title}
      </button>

      <div
        className={`flex shrink-0 items-center gap-0.5 transition-opacity ${
          active
            ? "opacity-100"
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
          className="rounded p-1 text-stone-500 hover:bg-white/80 hover:text-stone-900"
        >
          <Pencil className="h-3 w-3" aria-hidden="true" />
        </button>
        <button
          type="button"
          onClick={() => setMode("confirming-delete")}
          aria-label={`Delete ${thread.title}`}
          title="Delete"
          className="rounded p-1 text-stone-500 hover:bg-rose-100 hover:text-rose-700"
        >
          <Trash2 className="h-3 w-3" aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}
