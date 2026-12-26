import { ChevronDown, ChevronRight, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";

interface ThinkingBlockProps {
  thinking: string;
  isStreaming: boolean;
  hasContent: boolean;
}

/**
 * Collapsible reasoning section rendered above assistant answer text.
 * Auto-expands while thinking streams in, auto-collapses once answer text
 * begins, and starts collapsed for reloaded historical messages.
 */
export function ThinkingBlock({
  thinking,
  isStreaming,
  hasContent,
}: ThinkingBlockProps) {
  const isThinkingActive = isStreaming && !hasContent;
  const [expanded, setExpanded] = useState<boolean>(() => isThinkingActive);
  const userToggledRef = useRef(false);

  useEffect(() => {
    if (!userToggledRef.current) {
      setExpanded(isThinkingActive);
    }
  }, [isThinkingActive]);

  const handleToggle = () => {
    userToggledRef.current = true;
    setExpanded((prev) => !prev);
  };

  return (
    <div className="mb-2">
      <button
        type="button"
        onClick={handleToggle}
        aria-expanded={expanded}
        className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-1 text-xs font-medium text-stone-500 transition hover:bg-stone-100 hover:text-stone-700"
      >
        {expanded ? (
          <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
        ) : (
          <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
        )}
        <Sparkles
          className={`h-3 w-3 ${isThinkingActive ? "animate-pulse text-amber-500" : "text-stone-400"}`}
          aria-hidden="true"
        />
        <span>{isThinkingActive ? "Thinking..." : "Thought process"}</span>
      </button>

      {expanded && (
        <div className="mt-1.5 ml-2 border-l-2 border-stone-200 pl-3 py-1 text-xs leading-relaxed text-stone-600 whitespace-pre-wrap break-words">
          {thinking}
        </div>
      )}
    </div>
  );
}
