import { memo, useMemo, type ReactNode } from "react";
import { tokenizeLine, type TokenType } from "../lib/highlight";

const TOKEN_CLASS: Record<TokenType, string> = {
  plain: "",
  kw: "tok-kw",
  str: "tok-str",
  num: "tok-num",
  fn: "tok-fn",
  com: "tok-com",
  tag: "tok-tag",
  key: "tok-key",
  op: "tok-op",
};

function highlightSearch(text: string, needle: string): ReactNode {
  if (!needle) return text;
  const lower = text.toLowerCase();
  const q = needle.toLowerCase();
  const out: ReactNode[] = [];
  let cursor = 0;
  let matchIdx = lower.indexOf(q, cursor);
  let k = 0;
  while (matchIdx !== -1) {
    if (matchIdx > cursor) out.push(text.slice(cursor, matchIdx));
    out.push(
      <mark
        key={k++}
        className="rounded-[2px] bg-warn/35 px-[1px] text-ink"
      >
        {text.slice(matchIdx, matchIdx + needle.length)}
      </mark>,
    );
    cursor = matchIdx + needle.length;
    matchIdx = lower.indexOf(q, cursor);
  }
  if (out.length === 0) return text;
  if (cursor < text.length) out.push(text.slice(cursor));
  return out;
}

interface CodeViewerProps {
  code: string;
  language?: string;
  showLineNumbers?: boolean;
  wrap?: boolean;
  searchQuery?: string;
  maxHeightClass?: string;
  className?: string;
}

function CodeViewerInner({
  code,
  language,
  showLineNumbers = false,
  wrap = false,
  searchQuery = "",
  maxHeightClass = "max-h-[28rem]",
  className = "",
}: CodeViewerProps) {
  const needle = searchQuery.trim();
  const lines = useMemo(() => {
    const rawLines = code.split("\n");
    return rawLines.map((line) => tokenizeLine(line, language));
  }, [code, language]);

  const gutterWidth = lines.length >= 1000 ? "w-9" : lines.length >= 100 ? "w-7" : "w-5";

  return (
    <div
      className={`overflow-auto font-mono text-[12px] leading-5.5 text-ink ${maxHeightClass} ${className}`}
    >
      <div className={wrap ? "min-w-0" : "min-w-max"}>
        {lines.map((tokens, lineIndex) => {
          const lineMatches =
            needle.length > 0 &&
            tokens.some((tok) => tok.text.toLowerCase().includes(needle.toLowerCase()));
          return (
            <div
              key={lineIndex}
              className={`flex px-3 ${
                lineMatches ? "bg-warn/10" : "hover:bg-hover/35"
              }`}
            >
              {showLineNumbers && (
                <span
                  aria-hidden="true"
                  className={`${gutterWidth} mr-3 shrink-0 select-none text-right text-[11px] tabular-nums text-faint/60`}
                >
                  {lineIndex + 1}
                </span>
              )}
              <code
                className={`flex-1 ${
                  wrap ? "whitespace-pre-wrap break-words" : "whitespace-pre"
                }`}
              >
                {tokens.length === 0
                  ? " "
                  : tokens.map((tok, tokIdx) => {
                      const cls = TOKEN_CLASS[tok.type];
                      const rendered = needle ? highlightSearch(tok.text, needle) : tok.text;
                      return cls ? (
                        <span key={tokIdx} className={cls}>
                          {rendered}
                        </span>
                      ) : (
                        <span key={tokIdx}>{rendered}</span>
                      );
                    })}
              </code>
            </div>
          );
        })}
      </div>
    </div>
  );
}

const CodeViewer = memo(CodeViewerInner);
export default CodeViewer;
