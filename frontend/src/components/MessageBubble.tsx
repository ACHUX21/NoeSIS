import { isValidElement, memo, useState, type ReactNode } from "react";
import Markdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import type { ArchiveCandidate, ChatMessage, LiveCtf } from "../types";
import { DELEGATION_AGENTS, agentMeta, toolLabel } from "../lib/agents";
import ChatChallengeCards from "./ChatChallengeCards";
import CodeViewer from "./CodeViewer";
import { useToast } from "./ToastHost";
import { Icon } from "./icons";

function extractText(node: ReactNode): string {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(extractText).join("");
  if (isValidElement<{ children?: ReactNode }>(node)) return extractText(node.props.children);
  return "";
}

function CodeBlock({
  children,
  onSaveSnippet,
}: {
  children?: ReactNode;
  onSaveSnippet?: (draft: { title: string; kind: string; content: string }) => void;
}) {
  const { toast } = useToast();
  const [copied, setCopied] = useState(false);
  const [wrap, setWrap] = useState(false);
  const langMatch = isValidElement<{ className?: string }>(children)
    ? /language-([a-zA-Z0-9_-]+)/.exec(children.props.className ?? "")
    : null;
  const language = langMatch?.[1] ?? "code";
  const raw = extractText(children).replace(/\n$/, "");
  const lineCount = raw ? raw.split("\n").length : 1;

  async function copyCode() {
    try {
      await navigator.clipboard.writeText(raw);
      setCopied(true);
      toast({ title: "Code copied", tone: "success", durationMs: 1800 });
      window.setTimeout(() => setCopied(false), 1400);
    } catch {
      toast({ title: "Clipboard unavailable", tone: "warn" });
    }
  }

  return (
    <div className="ops-card my-3.5 overflow-hidden rounded-2xl border border-line/90 bg-app shadow-xs">
      <div className="flex items-center gap-2 border-b border-line/70 bg-sidebar/75 px-3 py-1.5">
        <span className="rounded border border-line bg-app/70 px-1.5 py-0.5 font-mono text-[10px] font-medium tracking-wider text-accent uppercase">
          {language}
        </span>
        <span className="font-mono text-[10px] text-faint tabular-nums">
          {lineCount} line{lineCount === 1 ? "" : "s"}
        </span>
        <div className="ml-auto flex items-center gap-1">
          <button
            type="button"
            onClick={() => setWrap((v) => !v)}
            title={wrap ? "Disable word wrap" : "Enable word wrap"}
            className={`rounded-md p-1 transition-colors ${
              wrap ? "bg-accent-soft text-accent" : "text-faint hover:bg-hover hover:text-ink"
            }`}
            aria-label="Toggle word wrap"
          >
            <Icon name="wrap-text" className="h-3 w-3" />
          </button>
          {onSaveSnippet && (
            <button
              type="button"
              onClick={() =>
                onSaveSnippet({
                  title: `Snippet (${language})`,
                  kind: "code_snippet",
                  content: raw,
                })
              }
              className="hidden items-center gap-1 rounded-md px-2 py-0.5 font-mono text-[10px] text-muted transition-colors hover:bg-accent-soft hover:text-accent sm:inline-flex"
            >
              <Icon name="book" className="h-3 w-3" />
              Save
            </button>
          )}
          <button
            type="button"
            onClick={() => void copyCode()}
            className="flex items-center gap-1 rounded-md px-2 py-0.5 font-mono text-[10.5px] text-muted transition-colors hover:bg-hover hover:text-ink"
          >
            <Icon name={copied ? "check" : "copy"} className={`h-3 w-3 ${copied ? "text-success" : ""}`} />
            {copied ? "Copied" : "Copy"}
          </button>
        </div>
      </div>
      <CodeViewer
        code={raw}
        language={language}
        showLineNumbers={lineCount > 2}
        wrap={wrap}
        className="py-2.5"
      />
    </div>
  );
}

function createMarkdownComponents(
  onSaveSnippet?: (draft: { title: string; kind: string; content: string }) => void,
): Components {
  return {
    p: ({ children }) => <p className="my-2.5 first:mt-0 last:mb-0">{children}</p>,
    h1: ({ children }) => (
      <h1 className="font-display mt-5 mb-2 text-lg font-semibold tracking-tight text-ink">
        {children}
      </h1>
    ),
    h2: ({ children }) => (
      <h2 className="font-display mt-4 mb-1.5 text-base font-semibold tracking-tight text-ink">
        {children}
      </h2>
    ),
    h3: ({ children }) => <h3 className="mt-3.5 mb-1 text-sm font-semibold text-ink">{children}</h3>,
    h4: ({ children }) => <h4 className="mt-3 mb-1 text-sm font-medium text-ink">{children}</h4>,
    ul: ({ children }) => <ul className="my-2.5 ml-5 list-disc space-y-1.5">{children}</ul>,
    ol: ({ children }) => <ol className="my-2.5 ml-5 list-decimal space-y-1.5">{children}</ol>,
    li: ({ children }) => <li className="pl-0.5">{children}</li>,
    a: ({ href, children }) => {
      const safe = href && /^(?:https?:|mailto:)/i.test(href);
      if (!safe) {
        return <span className="text-muted underline decoration-line">{children}</span>;
      }
      return (
        <a
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          className="text-accent underline decoration-accent/40 underline-offset-2 hover:text-accent-hover hover:decoration-accent"
        >
          {children}
        </a>
      );
    },
    strong: ({ children }) => <strong className="font-semibold text-ink">{children}</strong>,
    code: ({ className, children }) => (
      <code
        className={`font-mono text-[12.5px]${
          className
            ? ` ${className}`
            : " rounded-md border border-line/60 bg-hover/70 px-1.5 py-0.5 text-ink"
        }`}
      >
        {children}
      </code>
    ),
    pre: ({ children }) => <CodeBlock onSaveSnippet={onSaveSnippet}>{children}</CodeBlock>,
    blockquote: ({ children }) => (
      <blockquote className="my-3 rounded-r-xl border-l-2 border-accent/60 bg-accent-soft/25 py-2 pr-3.5 pl-3.5 text-muted">
        {children}
      </blockquote>
    ),
    hr: () => <hr className="my-4 border-line/80" />,
    table: ({ children }) => (
      <div className="my-3 overflow-x-auto rounded-xl border border-line">
        <table className="w-full border-collapse text-xs">{children}</table>
      </div>
    ),
    th: ({ children }) => (
      <th className="border-b border-line bg-hover/80 px-3 py-2 text-left font-mono text-[11px] font-medium text-ink">
        {children}
      </th>
    ),
    td: ({ children }) => (
      <td className="border-t border-line/70 px-3 py-2 text-muted">{children}</td>
    ),
  };
}

const defaultMarkdownComponents = createMarkdownComponents();

export function MarkdownText({
  text,
  onSaveSnippet,
}: {
  text: string;
  onSaveSnippet?: (draft: { title: string; kind: string; content: string }) => void;
}) {
  const components = onSaveSnippet
    ? createMarkdownComponents(onSaveSnippet)
    : defaultMarkdownComponents;
  return (
    <Markdown
      remarkPlugins={[remarkGfm]}
      components={components}
      disallowedElements={["img"]}
      unwrapDisallowed
    >
      {text}
    </Markdown>
  );
}

interface MessageBubbleProps {
  message: ChatMessage;
  sessionId?: string;
  activeLab?: LiveCtf | null;
  writable?: boolean;
  onOpenAgentChat?: (agent: string) => void;
  onLaunchChallenge?: (candidate: ArchiveCandidate) => Promise<void>;
  onOpenArchive?: () => void;
  onCaptureToNotebook?: (draft: { title: string; kind: string; content: string }) => void;
}

function MessageBubbleInner({
  message,
  sessionId,
  activeLab,
  writable = true,
  onOpenAgentChat,
  onLaunchChallenge,
  onOpenArchive,
  onCaptureToNotebook,
}: MessageBubbleProps) {
  const { toast } = useToast();
  const [copied, setCopied] = useState(false);
  const [showActivity, setShowActivity] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(message.text);
      setCopied(true);
      toast({ title: "Response copied", tone: "success", durationMs: 1800 });
      window.setTimeout(() => setCopied(false), 1400);
    } catch {
      toast({ title: "Clipboard unavailable", tone: "warn" });
    }
  }

  if (message.role === "user") {
    const isHint = /^\/hint\b/i.test(message.text.trim());
    return (
      <div className="animate-fade-up flex justify-end">
        <div className="ops-card max-w-[82%] rounded-[22px] rounded-br-md border border-line/60 bg-hover/95 px-4 py-2.5 text-[15px] leading-6.5 break-words whitespace-pre-wrap text-ink shadow-xs">
          {isHint && (
            <span className="mr-2 inline-flex items-center gap-1 rounded-full border border-warn/30 bg-warn/15 px-2 py-0.5 font-mono text-[10px] font-medium text-warn">
              /hint · −5 pts
            </span>
          )}
          {isHint ? message.text.replace(/^\/hint\s*/i, "") || "Short hint requested" : message.text}
        </div>
      </div>
    );
  }

  const toolCalls = message.toolCalls ?? [];
  const runningCall = toolCalls.find((call) => call.status === "running");
  const agents = message.agents ?? [];
  const challenges = message.challenges ?? [];
  const hasSteps = toolCalls.length > 0;
  const primaryAgent = agents[0] ? agentMeta(agents[0]) : null;
  const waitingForFirstToken = message.streaming && !message.text;

  const activitySummary = runningCall
    ? DELEGATION_AGENTS.has(runningCall.name)
      ? `${agentMeta(runningCall.name).label} is thinking…`
      : `${toolLabel(runningCall.name)}…`
    : agents.length > 0
      ? `${agents.map((a) => agentMeta(a).label).join(" · ")}${hasSteps ? ` · ${toolCalls.length} step${toolCalls.length === 1 ? "" : "s"}` : ""}`
      : hasSteps
        ? `${toolCalls.length} step${toolCalls.length === 1 ? "" : "s"}`
        : null;

  return (
    <div className="group animate-fade-up flex gap-3.5">
      <span
        className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border bg-card transition-all ${
          message.streaming
            ? "border-accent/60 text-accent shadow-[0_0_12px_-2px_var(--tn-accent)]"
            : primaryAgent
              ? `${primaryAgent.className}`
              : "border-line/90 text-accent/90"
        }`}
        aria-hidden="true"
      >
        <Icon
          name={message.streaming ? "sparkles" : "spark"}
          className={`h-3.5 w-3.5 ${message.streaming ? "animate-pulse" : ""}`}
          strokeWidth={2}
        />
      </span>

      <div className="min-w-0 flex-1">
        {(activitySummary || message.error) && (
          <div className="mb-1.5 flex flex-wrap items-center gap-2">
            {activitySummary && (
              <button
                type="button"
                onClick={() => hasSteps && setShowActivity((prev) => !prev)}
                disabled={!hasSteps}
                aria-expanded={hasSteps ? showActivity : undefined}
                className="inline-flex items-center gap-1.5 rounded-full border border-transparent px-2 py-0.5 text-[11.5px] font-medium text-muted transition-colors hover:border-line hover:bg-card/80 hover:text-ink disabled:cursor-default disabled:hover:border-transparent disabled:hover:bg-transparent"
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    runningCall
                      ? "animate-pulse bg-accent"
                      : primaryAgent
                        ? primaryAgent.dotClassName
                        : "bg-success"
                  }`}
                />
                <span>{activitySummary}</span>
                {hasSteps && (
                  <Icon
                    name="chevron-right"
                    className={`h-3 w-3 text-faint transition-transform ${
                      showActivity ? "rotate-90" : ""
                    }`}
                  />
                )}
              </button>
            )}
            {message.error && (
              <span className="rounded-full border border-danger/30 bg-danger/10 px-2 py-0.5 font-mono text-[10px] font-medium text-danger">
                error
              </span>
            )}
          </div>
        )}

        {hasSteps && (showActivity || Boolean(runningCall)) && (
          <div className="mb-2.5 flex flex-wrap items-center gap-1.5">
            {toolCalls.map((call) => {
              const delegation = DELEGATION_AGENTS.has(call.name);
              const style = agentMeta(call.name);
              const running = call.status === "running";
              const content = (
                <>
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      running ? "animate-pulse bg-accent" : style.dotClassName
                    }`}
                  />
                  <span className="text-ink/90">
                    {delegation ? style.label : toolLabel(call.name)}
                  </span>
                  {delegation && call.newSession === false && (
                    <span className="text-faint">· cont</span>
                  )}
                  <span className={running ? "text-accent" : "text-success"}>
                    {running ? "…" : "✓"}
                  </span>
                </>
              );

              if (delegation && onOpenAgentChat) {
                return (
                  <button
                    key={call.id}
                    type="button"
                    onClick={() => onOpenAgentChat(call.name)}
                    title={`Inspect ${style.label} thread`}
                    className="inline-flex items-center gap-1.5 rounded-full border border-line bg-card/85 px-2.5 py-0.5 font-mono text-[10.5px] transition-colors hover:border-line-strong hover:bg-hover"
                  >
                    {content}
                  </button>
                );
              }
              return (
                <span
                  key={call.id}
                  className="inline-flex items-center gap-1.5 rounded-full border border-line bg-card/65 px-2.5 py-0.5 font-mono text-[10.5px]"
                >
                  {content}
                </span>
              );
            })}
          </div>
        )}

        {waitingForFirstToken ? (
          <div className="space-y-2 py-1" role="status" aria-label="Generating response">
            <div className="inline-flex items-center gap-2 rounded-full border border-line bg-card/75 px-3 py-1 font-mono text-[11px] text-muted">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" />
              <span>
                {runningCall
                  ? DELEGATION_AGENTS.has(runningCall.name)
                    ? `${agentMeta(runningCall.name).label} is analyzing…`
                    : `Running ${toolLabel(runningCall.name).toLowerCase()}…`
                  : "NoeSIS is reasoning…"}
              </span>
            </div>
            <div className="space-y-1.5 pt-0.5">
              <div className="ops-shimmer h-2.5 w-3/4 rounded-full" />
              <div className="ops-shimmer h-2.5 w-1/2 rounded-full" />
            </div>
          </div>
        ) : (
          <div
            className={`md-prose text-[15px] leading-7.5 break-words ${
              message.error ? "text-danger" : "text-ink"
            }`}
          >
            <MarkdownText text={message.text} onSaveSnippet={onCaptureToNotebook} />
            {message.streaming && <span className="caret" />}
          </div>
        )}

        {challenges.length > 0 && (
          <ChatChallengeCards
            challenges={challenges}
            sessionId={sessionId}
            activeLab={activeLab}
            writable={writable}
            onLaunchChallenge={onLaunchChallenge}
            onOpenArchive={onOpenArchive}
          />
        )}

        {!message.streaming && !message.error && message.text && (
          <div className="mt-2 flex items-center gap-1 opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100">
            <button
              type="button"
              onClick={() => void copy()}
              className="flex items-center gap-1 rounded-lg px-2 py-1 font-mono text-[10.5px] text-faint transition-colors hover:bg-hover hover:text-ink"
              aria-label="Copy response"
            >
              <Icon name={copied ? "check" : "copy"} className={`h-3 w-3 ${copied ? "text-success" : ""}`} />
              {copied ? "Copied" : "Copy"}
            </button>
            {onOpenAgentChat &&
              agents.map((agent) => {
                const hasCalls = toolCalls.some((call) => call.name === agent);
                if (!hasCalls) return null;
                const style = agentMeta(agent);
                return (
                  <button
                    key={agent}
                    type="button"
                    onClick={() => onOpenAgentChat(agent)}
                    className="flex items-center gap-1 rounded-lg px-2 py-1 font-mono text-[10.5px] text-faint transition-colors hover:bg-hover hover:text-ink"
                  >
                    <Icon name="users" className="h-3 w-3" />
                    {style.label} thread
                  </button>
                );
              })}
          </div>
        )}
      </div>
    </div>
  );
}

const MessageBubble = memo(MessageBubbleInner);
export default MessageBubble;
