import { Check, Copy } from "lucide-react";
import {
  type ReactElement,
  type ReactNode,
  isValidElement,
  useEffect,
  useRef,
  useState,
} from "react";

const COPY_FEEDBACK_MS = 1500;

function extractTextContent(node: ReactNode): string {
  if (typeof node === "string" || typeof node === "number") {
    return String(node);
  }
  if (Array.isArray(node)) {
    return node.map(extractTextContent).join("");
  }
  if (isValidElement<{ children?: ReactNode }>(node)) {
    return extractTextContent(node.props.children);
  }
  return "";
}

function extractLanguage(className?: string): string {
  if (!className) {
    return "text";
  }
  const match = /(?:^|\s)language-([\w#+.-]+)/.exec(className);
  return match ? match[1] : "text";
}

interface CodeBlockProps {
  children?: ReactNode;
}

/**
 * Xcode Light–style fenced code block card with subtle header bar, horizontal
 * scrolling, and one-click clipboard copy across highlighted spans.
 */
export function CodeBlock({ children }: CodeBlockProps) {
  const [copied, setCopied] = useState(false);
  const resetTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (resetTimerRef.current !== null) {
        window.clearTimeout(resetTimerRef.current);
      }
    };
  }, []);

  const codeElement = isValidElement<{
    className?: string;
    children?: ReactNode;
  }>(children)
    ? (children as ReactElement<{ className?: string; children?: ReactNode }>)
    : null;

  const language = extractLanguage(codeElement?.props.className);
  const rawCode = extractTextContent(codeElement?.props.children ?? children).replace(
    /\n$/,
    "",
  );

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(rawCode);
      setCopied(true);
      if (resetTimerRef.current !== null) {
        window.clearTimeout(resetTimerRef.current);
      }
      resetTimerRef.current = window.setTimeout(() => {
        setCopied(false);
        resetTimerRef.current = null;
      }, COPY_FEEDBACK_MS);
    } catch {
      // Clipboard API may be unavailable in insecure/restricted contexts.
    }
  };

  return (
    <div className="my-4 overflow-hidden rounded-2xl bg-[#F6F8FB] ring-1 ring-black/[0.06]">
      <div className="flex items-center justify-between border-b border-black/[0.05] bg-[#EDF0F5]/90 px-3.5 py-2">
        <span className="font-mono text-[11px] font-medium text-[#5A6070]">
          {language}
        </span>
        <button
          type="button"
          onClick={() => void handleCopy()}
          aria-label={copied ? "Copied code" : "Copy code"}
          className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium text-[#6E6E73] transition hover:bg-black/[0.06] hover:text-[#1D1D1F]"
        >
          {copied ? (
            <>
              <Check
                className="h-3 w-3 text-[#34C759]"
                aria-hidden="true"
              />
              <span className="text-[#1F7A38]">Copied</span>
            </>
          ) : (
            <>
              <Copy className="h-3 w-3" aria-hidden="true" />
              <span>Copy</span>
            </>
          )}
        </button>
      </div>
      <pre className="overflow-x-auto p-4 font-mono text-[12.5px] leading-[1.6] text-[#1D1D1F]">
        {children}
      </pre>
    </div>
  );
}
