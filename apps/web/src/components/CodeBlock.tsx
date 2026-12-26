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
 * Fenced code block wrapper with language label header, horizontal scrolling,
 * and one-click clipboard copy (extracting raw text across highlight spans).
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
    <div className="my-3 overflow-hidden rounded-xl border border-stone-200 bg-white">
      <div className="flex items-center justify-between border-b border-stone-200 bg-stone-100 px-3 py-1.5">
        <span className="font-mono text-[11px] font-medium text-stone-500">
          {language}
        </span>
        <button
          type="button"
          onClick={() => void handleCopy()}
          aria-label={copied ? "Copied code" : "Copy code"}
          className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-medium text-stone-600 transition hover:bg-stone-200/70 hover:text-stone-900"
        >
          {copied ? (
            <>
              <Check className="h-3 w-3 text-emerald-600" aria-hidden="true" />
              <span className="text-emerald-700">Copied</span>
            </>
          ) : (
            <>
              <Copy className="h-3 w-3" aria-hidden="true" />
              <span>Copy</span>
            </>
          )}
        </button>
      </div>
      <pre className="overflow-x-auto p-3 font-mono text-xs leading-relaxed text-stone-800">
        {children}
      </pre>
    </div>
  );
}
