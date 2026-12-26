import { Search, X } from "lucide-react";

interface ThreadSearchInputProps {
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
}

/** Search input filtering threads across titles and message content. */
export function ThreadSearchInput({
  value,
  onChange,
  disabled = false,
}: ThreadSearchInputProps) {
  return (
    <div className="relative">
      <Search
        className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-stone-400"
        aria-hidden="true"
      />
      <input
        type="search"
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Escape" && value) {
            event.preventDefault();
            onChange("");
          }
        }}
        placeholder="Search chats..."
        aria-label="Search chats"
        className="w-full rounded-lg border border-stone-200 bg-white py-1.5 pl-8 pr-7 text-xs text-stone-800 placeholder:text-stone-400 transition focus:border-stone-400 focus:outline-none disabled:cursor-not-allowed disabled:bg-stone-100"
      />
      {value && !disabled && (
        <button
          type="button"
          onClick={() => onChange("")}
          aria-label="Clear search"
          className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded p-0.5 text-stone-400 hover:bg-stone-100 hover:text-stone-700"
        >
          <X className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      )}
    </div>
  );
}
