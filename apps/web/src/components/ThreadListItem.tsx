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
 * inline rename (`<= 50` chars), and one-click delete.
 */
export function ThreadListItem({
  thread,
  active,
  onSelect,
  onRename,
  onDelete,
}: ThreadListItemProps) {
  const [editing, setEditing] = useState(false);
  const [draftTitle, setDraftTitle] = useState(thread.title);
  const [submitting, setSubmitting] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    setDraftTitle(thread.title);
  }, [thread.title]);

  useEffect(() => {
    if (editing) {
      inputRef.current?.focus();
      inputRef.current?.select();
    }
  }, [editing]);

  const trimmedDraft = draftTitle.trim();
  const isDraftValid =
    trimmedDraft.length > 0 && trimmedDraft.length <= THREAD_TITLE_MAX_LENGTH;

  async function handleSaveRename(event?: FormEvent) {
    event?.preventDefault();
    if (!isDraftValid || submitting) {
      return;
    }
    if (trimmedDraft === thread.title) {
      setEditing(false);
      return;
    }
    setSubmitting(true);
    const saved = await onRename(thread.id, trimmedDraft);
    setSubmitting(false);
    if (saved) {
      setEditing(false);
    }
  }

  async function handleDelete() {
    if (submitting) {
      return;
    }
    setSubmitting(true);
    await onDelete(thread.id);
    setSubmitting(false);
  }

  if (editing) {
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
              setEditing(false);
            }
          }}
          onBlur={() => {
            if (!submitting) {
              setDraftTitle(thread.title);
              setEditing(false);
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
            setEditing(false);
          }}
          aria-label="Cancel rename"
          className="rounded-md p-1 text-[#5A6070] hover:bg-black/[0.05]"
        >
          <X className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </form>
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
            setEditing(true);
          }}
          aria-label={`Rename ${thread.title}`}
          title="Rename"
          className="rounded-md p-1 text-[#5A6070] transition hover:bg-black/[0.06] hover:text-[#17181C]"
        >
          <Pencil className="h-3 w-3" aria-hidden="true" />
        </button>
        <button
          type="button"
          disabled={submitting}
          onClick={() => void handleDelete()}
          aria-label={`Delete ${thread.title}`}
          title="Delete"
          className="rounded-md p-1 text-[#5A6070] transition hover:bg-[#FFECEB] hover:text-[#BF261E] disabled:opacity-50"
        >
          <Trash2 className="h-3 w-3" aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}
