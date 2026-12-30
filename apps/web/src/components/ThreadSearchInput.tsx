import { Search, X } from "lucide-react";

interface ThreadSearchInputProps {
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
}

/** Spotlight-style recessed search field filtering threads by title or message content. */
export function ThreadSearchInput({
  value,
  onChange,
  disabled = false,
}: ThreadSearchInputProps) {
  return (
    <div className="relative">
      <Search
        className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#848B9C]"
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
        placeholder="Search titles..."
        aria-label="Search chat titles"
        className="w-full rounded-[10px] bg-white/60 py-1.5 pl-8 pr-7 text-[12.5px] text-[#17181C] placeholder:text-[#848B9C] ring-1 ring-black/[0.045] transition focus:bg-white focus:outline-none focus:ring-[3px] focus:ring-[#007AFF]/18 disabled:cursor-not-allowed disabled:opacity-50"
      />
      {value && !disabled && (
        <button
          type="button"
          onClick={() => onChange("")}
          aria-label="Clear search"
          className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded-full p-0.5 text-[#848B9C] transition hover:bg-black/[0.06] hover:text-[#17181C]"
        >
          <X className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      )}
    </div>
  );
}
