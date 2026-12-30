import { memo } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import remarkGfm from "remark-gfm";
import { CodeBlock } from "./CodeBlock";

const ALLOWED_PROTOCOLS = new Set(["http:", "https:", "mailto:"]);

function sanitizeUrl(url: string): string {
  const trimmed = url.trim();
  if (!trimmed) {
    return "";
  }
  if (trimmed.startsWith("#") || trimmed.startsWith("/")) {
    return trimmed;
  }
  try {
    const parsed = new URL(trimmed);
    return ALLOWED_PROTOCOLS.has(parsed.protocol) ? trimmed : "";
  } catch {
    return "";
  }
}

const MARKDOWN_COMPONENTS: Components = {
  h1: ({ children }) => (
    <h1 className="mb-3 mt-6 font-display text-[21px] font-semibold tracking-[-0.02em] text-[#1D1D1F] first:mt-0">
      {children}
    </h1>
  ),
  h2: ({ children }) => (
    <h2 className="mb-2.5 mt-5 font-display text-[17px] font-semibold tracking-[-0.015em] text-[#1D1D1F] first:mt-0">
      {children}
    </h2>
  ),
  h3: ({ children }) => (
    <h3 className="mb-2 mt-4 font-display text-[15px] font-semibold tracking-[-0.01em] text-[#1D1D1F] first:mt-0">
      {children}
    </h3>
  ),
  h4: ({ children }) => (
    <h4 className="mb-1.5 mt-3 text-[14px] font-semibold text-[#1D1D1F] first:mt-0">
      {children}
    </h4>
  ),
  p: ({ children }) => (
    <p className="mb-3.5 leading-[1.65] last:mb-0">{children}</p>
  ),
  ul: ({ children }) => (
    <ul className="mb-3.5 list-disc space-y-1.5 pl-5 marker:text-[#86868B] last:mb-0">
      {children}
    </ul>
  ),
  ol: ({ children }) => (
    <ol className="mb-3.5 list-decimal space-y-1.5 pl-5 marker:text-[#6E6E73] last:mb-0">
      {children}
    </ol>
  ),
  li: ({ children }) => <li className="leading-[1.62]">{children}</li>,
  blockquote: ({ children }) => (
    <blockquote className="my-3.5 rounded-r-xl border-l-[3px] border-[#007AFF]/40 bg-[#F5F5F7]/60 py-2 pl-4 pr-3 text-[#48484A]">
      {children}
    </blockquote>
  ),
  hr: () => <hr className="my-6 border-black/[0.07]" />,
  a: ({ href, children }) => {
    const safeHref = href ? sanitizeUrl(href) : "";
    if (!safeHref) {
      return <span className="text-[#1D1D1F]">{children}</span>;
    }
    return (
      <a
        href={safeHref}
        target="_blank"
        rel="noopener noreferrer"
        className="font-medium text-[#007AFF] underline decoration-[#007AFF]/30 underline-offset-[3px] transition hover:text-[#0066D6] hover:decoration-[#0066D6]"
      >
        {children}
      </a>
    );
  },
  pre: ({ children }) => <CodeBlock>{children}</CodeBlock>,
  code: ({ className, children, ...props }) => {
    // Fenced code blocks receive a `language-*` or `hljs` class from rehype-highlight.
    const isBlockCode = Boolean(
      className && (className.includes("language-") || className.includes("hljs")),
    );
    if (isBlockCode) {
      return (
        <code className={className} {...props}>
          {children}
        </code>
      );
    }
    return (
      <code
        className="rounded-md bg-[#EEF1F6] px-1.5 py-[2px] font-mono text-[0.86em] font-medium text-[#17181C] ring-1 ring-black/[0.04]"
        {...props}
      >
        {children}
      </code>
    );
  },
  table: ({ children }) => (
    <div className="my-4 overflow-x-auto rounded-2xl ring-1 ring-black/[0.07]">
      <table className="min-w-full border-collapse text-left text-[13px]">
        {children}
      </table>
    </div>
  ),
  thead: ({ children }) => (
    <thead className="border-b border-black/[0.06] bg-[#F5F5F7] text-[#1D1D1F]">
      {children}
    </thead>
  ),
  tbody: ({ children }) => (
    <tbody className="divide-y divide-black/[0.05] bg-white">{children}</tbody>
  ),
  tr: ({ children }) => (
    <tr className="transition-colors hover:bg-[#F5F5F7]/50">{children}</tr>
  ),
  th: ({ children }) => (
    <th className="px-3.5 py-2.5 font-semibold whitespace-nowrap">{children}</th>
  ),
  td: ({ children }) => (
    <td className="px-3.5 py-2.5 align-top text-[#48484A]">{children}</td>
  ),
};

function normalizeCitationLines(markdown: string): string {
  // Outside fenced code blocks, turn bare `[1] Title — URL` lines into list items
  // so CommonMark doesn't collapse multiple sources onto a single line.
  const parts = markdown.split(/(```[\s\S]*?```)/g);
  return parts
    .map((part, idx) =>
      idx % 2 === 1 ? part : part.replace(/^(\[\d+\]\s+.+)$/gm, "- $1"),
    )
    .join("");
}

interface MarkdownContentProps {
  content: string;
  compact?: boolean;
}

/**
 * Safe GitHub-Flavored Markdown renderer with synchronous `highlight.js`
 * syntax highlighting styled for the Apple light-mode workspace.
 * Raw HTML is never executed (`rehype-raw` is omitted), and link protocols are
 * restricted to `http:`, `https:`, and `mailto:`.
 */
export const MarkdownContent = memo(function MarkdownContent({
  content,
  compact = false,
}: MarkdownContentProps) {
  const normalized = normalizeCitationLines(content);
  return (
    <div
      className={
        compact
          ? "text-[12.5px] leading-[1.55] text-[#1D1D1F] break-words"
          : "text-[15px] text-[#1D1D1F] break-words"
      }
    >
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[rehypeHighlight]}
        urlTransform={sanitizeUrl}
        components={MARKDOWN_COMPONENTS}
      >
        {normalized}
      </ReactMarkdown>
    </div>
  );
});
