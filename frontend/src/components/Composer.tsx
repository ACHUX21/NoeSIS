import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import type { AppSettings, Chat, LiveCtf, ModelInfo, Usage } from "../types";
import { formatTokens } from "../lib/format";
import { safeLocalLabUrl } from "../lib/live-ctfs";
import ModelPicker from "./ModelPicker";
import { useToast } from "./ToastHost";
import { Icon, type IconName } from "./icons";

interface SlashCommand {
  command: string;
  label: string;
  description: string;
  prompt: string;
  icon: IconName;
  tone: string;
  requiresLab?: boolean;
}

const SLASH_COMMANDS: SlashCommand[] = [
  {
    command: "/hint",
    label: "Conceptual hint",
    description: "Short nudge without spoilers or flags",
    prompt: "/hint ",
    icon: "zap",
    tone: "text-warn",
    requiresLab: true,
  },
  {
    command: "/xss",
    label: "Find XSS CTFs",
    description: "Discover recent browser & DOM XSS challenges",
    prompt: "Find me some new and interesting XSS CTFs",
    icon: "code",
    tone: "text-success",
  },
  {
    command: "/sqli",
    label: "Find SQLi CTFs",
    description: "Discover recent SQL injection web challenges",
    prompt: "Find recent interesting SQL injection CTF challenges",
    icon: "layers",
    tone: "text-success",
  },
  {
    command: "/auth",
    label: "Find Auth / JWT CTFs",
    description: "Session, JWT, and access-control web labs",
    prompt: "Find me recent JWT, session, and authorization web CTFs",
    icon: "lock",
    tone: "text-success",
  },
  {
    command: "/ssrf",
    label: "Find SSRF CTFs",
    description: "Server-side request forgery & proxy challenges",
    prompt: "Find recent SSRF and outbound trust-boundary web CTFs",
    icon: "globe",
    tone: "text-success",
  },
  {
    command: "/quiz",
    label: "Methodology quiz",
    description: "Examiner checks your reasoning step by step",
    prompt: "Quiz me on web vulnerability methodology and trust boundaries, one question at a time.",
    icon: "shield",
    tone: "text-purple",
  },
  {
    command: "/review",
    label: "Rubric review",
    description: "Request Examiner feedback on shared artifacts",
    prompt: "Please review my shared reasoning and artifacts against the attached formative rubric and propose criterion feedback.",
    icon: "clipboard",
    tone: "text-accent",
  },
];

interface ComposerProps {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  onStop: () => void;
  busy: boolean;
  disabled?: boolean;
  models: ModelInfo[];
  settings: AppSettings | null;
  usage: Usage;
  lastContext: Chat["lastContext"];
  activeLab?: LiveCtf | null;
  canRequestHint?: boolean;
  onRequestHint?: () => void;
  onOpenLabDock?: () => void;
  onOpenRepeater?: () => void;
  onSelectModel: (modelId: string) => void;
  onSelectEffort: (effort: string | null) => void;
  onOpenSettings: () => void;
}

export default function Composer({
  value,
  onChange,
  onSend,
  onStop,
  busy,
  disabled = false,
  models,
  settings,
  usage,
  lastContext,
  activeLab,
  canRequestHint = false,
  onRequestHint,
  onOpenLabDock,
  onOpenRepeater,
  onSelectModel,
  onSelectEffort,
  onOpenSettings,
}: ComposerProps) {
  const { toast } = useToast();
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const [slashDismissed, setSlashDismissed] = useState(false);
  const [slashIndex, setSlashIndex] = useState(0);
  const [copiedUrl, setCopiedUrl] = useState(false);

  useEffect(() => {
    const textarea = textareaRef.current;
    if (!textarea) return;
    textarea.style.height = "auto";
    textarea.style.height = `${Math.min(textarea.scrollHeight, 200)}px`;
  }, [value]);

  // Reset dismissal whenever the user clears or stops starting with "/"
  useEffect(() => {
    if (!value.startsWith("/")) {
      setSlashDismissed(false);
      setSlashIndex(0);
    }
  }, [value]);

  const slashQuery = value.startsWith("/") && !value.includes("\n") && !value.includes(" ")
    ? value.slice(1).toLowerCase()
    : null;

  const matchingCommands = useMemo(() => {
    if (slashQuery === null) return [];
    return SLASH_COMMANDS.filter((cmd) => {
      if (cmd.requiresLab && !activeLab) return cmd.command.includes(slashQuery);
      return (
        cmd.command.slice(1).includes(slashQuery) ||
        cmd.label.toLowerCase().includes(slashQuery) ||
        cmd.description.toLowerCase().includes(slashQuery)
      );
    });
  }, [slashQuery, activeLab]);

  const showSlashMenu = !disabled && !busy && !slashDismissed && matchingCommands.length > 0;

  useEffect(() => {
    setSlashIndex(0);
  }, [slashQuery]);

  const model = settings?.default_model ?? null;
  const selectedModel = models.find((item) => item.id === model) ?? null;
  const cachePct = usage.input_tokens
    ? Math.round((usage.cache_read_tokens / usage.input_tokens) * 100)
    : 0;
  const contextLength = lastContext?.contextLength ?? selectedModel?.context_length ?? null;
  const contextRatio =
    contextLength && lastContext?.inputTokens ? lastContext.inputTokens / contextLength : null;
  const contextPct = contextRatio === null ? null : Math.min(100, Math.round(contextRatio * 100));
  const contextLabel =
    contextRatio === null ? null : contextRatio < 0.01 ? "<1%" : `${Math.round(contextRatio * 100)}%`;

  const labUrl = activeLab ? safeLocalLabUrl(activeLab.lab_url) : null;

  function applyCommand(cmd: SlashCommand) {
    onChange(cmd.prompt);
    setSlashDismissed(true);
    window.setTimeout(() => textareaRef.current?.focus(), 0);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (showSlashMenu) {
      if (event.key === "ArrowDown") {
        event.preventDefault();
        setSlashIndex((i) => (i + 1) % matchingCommands.length);
        return;
      }
      if (event.key === "ArrowUp") {
        event.preventDefault();
        setSlashIndex((i) => (i - 1 + matchingCommands.length) % matchingCommands.length);
        return;
      }
      if (event.key === "Escape") {
        event.preventDefault();
        setSlashDismissed(true);
        return;
      }
      if ((event.key === "Tab" || event.key === "Enter") && !event.shiftKey) {
        const picked = matchingCommands[slashIndex];
        if (picked) {
          event.preventDefault();
          applyCommand(picked);
          return;
        }
      }
    }

    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      if (!busy && !disabled && value.trim()) onSend();
    }
  }

  async function copyLabUrl() {
    if (!labUrl) return;
    try {
      await navigator.clipboard.writeText(labUrl);
      setCopiedUrl(true);
      toast({ title: "Lab URL copied", detail: labUrl, tone: "success", durationMs: 2200 });
      window.setTimeout(() => setCopiedUrl(false), 1600);
    } catch {
      toast({ title: "Clipboard unavailable", tone: "warn" });
    }
  }

  return (
    <div className="relative">
      {showSlashMenu && (
        <div
          role="listbox"
          aria-label="Slash commands"
          className="ops-card animate-scale-in absolute right-0 bottom-full left-0 z-30 mb-2 overflow-hidden rounded-2xl border border-line-strong bg-sidebar/95 shadow-card backdrop-blur-xl"
        >
          <div className="flex items-center justify-between border-b border-line px-3.5 py-1.5 font-mono text-[10px] text-faint">
            <span className="font-semibold tracking-[0.12em] uppercase">Slash commands</span>
            <span>↑↓ · ↵ apply · Esc dismiss</span>
          </div>
          <div className="max-h-60 overflow-y-auto p-1.5">
            {matchingCommands.map((cmd, idx) => {
              const selected = idx === slashIndex;
              return (
                <button
                  key={cmd.command}
                  type="button"
                  role="option"
                  aria-selected={selected}
                  onMouseEnter={() => setSlashIndex(idx)}
                  onMouseDown={(event) => {
                    event.preventDefault();
                    applyCommand(cmd);
                  }}
                  className={`flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left transition-colors ${
                    selected ? "bg-hover text-ink" : "text-muted hover:bg-hover/60"
                  }`}
                >
                  <span
                    className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-lg border border-line bg-app ${cmd.tone}`}
                  >
                    <Icon name={cmd.icon} className="h-3.5 w-3.5" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-ink">{cmd.command}</span>
                      <span className="truncate text-[11px] text-muted">{cmd.label}</span>
                    </div>
                    <p className="truncate text-[10.5px] text-faint">{cmd.description}</p>
                  </div>
                  {cmd.requiresLab && activeLab && (
                    <span className="shrink-0 rounded border border-warn/30 bg-warn/10 px-1.5 py-0.5 font-mono text-[9px] text-warn">
                      −{activeLab.hint_cost} pts
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </div>
      )}

      <div className="ops-composer rounded-[24px] border border-line transition-all focus-within:border-accent/55">
        {activeLab && (
          <div className="flex flex-wrap items-center gap-2 rounded-t-[24px] border-b border-line bg-sidebar/65 px-4 py-2 text-[11px]">
            <button
              type="button"
              onClick={onOpenLabDock}
              className="flex min-w-0 items-center gap-1.5 text-left transition-colors hover:text-accent"
            >
              <span
                className={`h-2 w-2 shrink-0 rounded-full ${
                  activeLab.lab_status === "running"
                    ? "bg-success ring-2 ring-success/25"
                    : activeLab.lab_status === "starting"
                      ? "animate-pulse bg-accent"
                      : "bg-warn"
                }`}
              />
              <span className="truncate font-medium text-ink">{activeLab.challenge.title}</span>
              <span className="shrink-0 rounded border border-accent/25 bg-accent-soft px-1.5 py-0.5 font-mono text-[9.5px] font-semibold text-accent tabular-nums">
                {activeLab.points} pts
              </span>
            </button>
            <div className="ml-auto flex items-center gap-1">
              {labUrl && (
                <>
                  <button
                    type="button"
                    onClick={() => void copyLabUrl()}
                    title={`Copy ${labUrl}`}
                    aria-label="Copy lab URL"
                    className="inline-flex h-6 w-6 items-center justify-center rounded-md border border-line bg-app/90 text-muted transition-colors hover:border-line-strong hover:text-ink"
                  >
                    <Icon name={copiedUrl ? "check" : "copy"} className={`h-3 w-3 ${copiedUrl ? "text-success" : ""}`} />
                  </button>
                  {onOpenRepeater && (
                    <button
                      type="button"
                      onClick={onOpenRepeater}
                      className="hidden items-center gap-1 rounded-md border border-line bg-app/90 px-2 py-0.5 font-mono text-[10px] text-muted transition-colors hover:border-accent/40 hover:text-accent sm:inline-flex"
                    >
                      <Icon name="terminal" className="h-2.5 w-2.5" />
                      Repeater
                    </button>
                  )}
                  <a
                    href={labUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 rounded-md border border-success/35 bg-success/10 px-2 py-0.5 font-mono text-[10px] font-medium text-success transition-colors hover:bg-success/20"
                  >
                    Open lab
                    <Icon name="external" className="h-2.5 w-2.5" />
                  </a>
                </>
              )}
              {onRequestHint && (
                <button
                  type="button"
                  disabled={busy || disabled || !canRequestHint}
                  onClick={onRequestHint}
                  className="inline-flex items-center gap-1 rounded-md border border-warn/30 bg-warn/10 px-2 py-0.5 font-mono text-[10px] font-medium text-warn transition-colors hover:bg-warn/20 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  /hint (−{activeLab.hint_cost})
                </button>
              )}
            </div>
          </div>
        )}

        <textarea
          ref={textareaRef}
          aria-label="Message NoeSIS"
          value={value}
          rows={1}
          maxLength={12000}
          disabled={disabled}
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={
            activeLab
              ? "Ask about strategy, or type / for commands & /hint…"
              : "Message NoeSIS — ask for web CTFs, share notes, or type / for commands…"
          }
          autoFocus
          className="max-h-[200px] min-h-[54px] w-full resize-none bg-transparent px-4.5 pt-3.5 pb-2 text-[14.5px] leading-6 text-ink outline-none placeholder:text-faint disabled:cursor-not-allowed disabled:opacity-60"
        />

        <div className="flex items-center gap-1 px-2.5 pt-1 pb-2.5">
          <ModelPicker
            models={models}
            settings={settings}
            busy={busy}
            onSelectModel={onSelectModel}
            onSelectEffort={onSelectEffort}
            onOpenSettings={onOpenSettings}
          />

          <button
            type="button"
            disabled={busy || disabled}
            onClick={() => {
              setSlashDismissed(false);
              onChange(value.startsWith("/") ? "" : "/");
              window.setTimeout(() => textareaRef.current?.focus(), 0);
            }}
            title="Slash commands (/)"
            aria-label="Toggle slash commands menu"
            className={`hidden h-6 w-6 items-center justify-center rounded-md border font-mono text-[11px] font-semibold transition-colors sm:inline-flex ${
              showSlashMenu
                ? "border-accent/45 bg-accent-soft text-accent"
                : "border-transparent text-faint hover:border-line hover:bg-hover hover:text-ink"
            } disabled:opacity-40`}
          >
            /
          </button>

          <div className="ml-auto flex min-w-0 items-center gap-2.5 pl-2">
            {usage.requests > 0 ? (
              <span
                className="hidden items-center gap-1.5 font-mono text-[10px] text-faint tabular-nums md:flex"
                title={`Input ${usage.input_tokens.toLocaleString()} · Output ${usage.output_tokens.toLocaleString()} · Cache hit ${usage.cache_read_tokens.toLocaleString()} tokens · Cache write ${usage.cache_write_tokens.toLocaleString()}`}
              >
                <span>
                  {formatTokens(usage.input_tokens)}↗ {formatTokens(usage.output_tokens)}↘
                </span>
                {usage.cache_read_tokens > 0 && (
                  <>
                    <span className="opacity-40">·</span>
                    <span>cache {cachePct}%</span>
                  </>
                )}
                {contextLabel !== null && contextPct !== null && (
                  <>
                    <span className="opacity-40">·</span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-1.5 w-9 overflow-hidden rounded-full bg-hover">
                        <span
                          className={`block h-full rounded-full transition-[width] duration-300 ${
                            contextPct > 90
                              ? "bg-danger"
                              : contextPct > 75
                                ? "bg-warn"
                                : "bg-accent"
                          }`}
                          style={{ width: `${Math.max(4, contextPct)}%` }}
                        />
                      </span>
                      <span>{contextLabel}</span>
                    </span>
                  </>
                )}
              </span>
            ) : (
              <span className="hidden font-mono text-[10px] text-faint md:block">
                Enter ↵ · / commands
              </span>
            )}

            <button
              type="button"
              onClick={busy ? onStop : onSend}
              disabled={!busy && (disabled || !value.trim())}
              aria-label={busy ? "Stop generating" : "Send message"}
              className="ops-card flex h-8.5 w-8.5 shrink-0 items-center justify-center rounded-full bg-accent text-on-accent shadow-xs transition-all hover:bg-accent-hover active:scale-95 disabled:cursor-not-allowed disabled:opacity-35"
            >
              <Icon name={busy ? "stop" : "send"} className="h-3.5 w-3.5" strokeWidth={2.2} />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
