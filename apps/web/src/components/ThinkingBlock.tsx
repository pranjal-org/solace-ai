import { ChevronDown, ChevronRight, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { MarkdownContent } from "./MarkdownContent";

interface ThinkingBlockProps {
  thinking: string;
  isStreaming: boolean;
  hasContent: boolean;
}

/**
 * Collapsible reasoning section rendered above assistant answer text.
 * Auto-expands with shimmer text while thinking streams in, auto-collapses
 * once answer text begins, and starts collapsed for historical messages.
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
    <div className="mb-3">
      <button
        type="button"
        onClick={handleToggle}
        aria-expanded={expanded}
        className="inline-flex items-center gap-1.5 rounded-full bg-[#F5F5F7] px-2.5 py-1 text-[12px] font-medium text-[#6E6E73] ring-1 ring-black/[0.04] transition hover:bg-[#E8E8ED] hover:text-[#1D1D1F]"
      >
        <Sparkles
          className={`h-3 w-3 ${isThinkingActive ? "animate-pulse text-[#007AFF]" : "text-[#86868B]"}`}
          aria-hidden="true"
        />
        <span className={isThinkingActive ? "text-shimmer" : undefined}>
          {isThinkingActive ? "Thinking..." : "Thought process"}
        </span>
        {expanded ? (
          <ChevronDown className="h-3.5 w-3.5 text-[#86868B]" aria-hidden="true" />
        ) : (
          <ChevronRight className="h-3.5 w-3.5 text-[#86868B]" aria-hidden="true" />
        )}
      </button>

      {expanded && (
        <div className="mt-2 ml-2 border-l-2 border-black/[0.08] py-1 pl-3.5 text-[#6E6E73]">
          <MarkdownContent content={thinking} compact />
        </div>
      )}
    </div>
  );
}
