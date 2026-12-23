import { useEffect, useRef, type KeyboardEvent } from "react";
import type { AppSettings, Chat, LiveCtf, ModelInfo, Usage } from "../types";
import { formatTokens } from "../lib/format";
import { safeLocalLabUrl } from "../lib/live-ctfs";
import ModelPicker from "./ModelPicker";
import { Icon } from "./icons";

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
  onSelectModel,
  onSelectEffort,
  onOpenSettings,
}: ComposerProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const textarea = textareaRef.current;
    if (!textarea) return;
    textarea.style.height = "auto";
    textarea.style.height = `${Math.min(textarea.scrollHeight, 200)}px`;
  }, [value]);

  const model = settings?.default_model ?? null;
  const selectedModel = models.find((item) => item.id === model) ?? null;
  const cachePct = usage.input_tokens
    ? Math.round((usage.cache_read_tokens / usage.input_tokens) * 100)
    : 0;
  const contextLength = lastContext?.contextLength ?? selectedModel?.context_length ?? null;
  const contextRatio =
    contextLength && lastContext?.inputTokens ? lastContext.inputTokens / contextLength : null;
  const contextLabel =
    contextRatio === null ? null : contextRatio < 0.01 ? "<1%" : `${Math.round(contextRatio * 100)}%`;

  const labUrl = activeLab ? safeLocalLabUrl(activeLab.lab_url) : null;

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      if (!busy && !disabled && value.trim()) onSend();
    }
  }

  return (
    <div className="rounded-[26px] border border-line bg-card/95 shadow-card transition-all focus-within:border-accent/45 focus-within:ring-2 focus-within:ring-accent/15">
      {activeLab && (
        <div className="flex flex-wrap items-center gap-2 rounded-t-[26px] border-b border-line bg-sidebar/60 px-4 py-2 text-[11px]">
          <button
            type="button"
            onClick={onOpenLabDock}
            className="flex min-w-0 items-center gap-1.5 text-left transition-colors hover:text-accent"
          >
            <span
              className={`h-2 w-2 shrink-0 rounded-full ${
                activeLab.lab_status === "running"
                  ? "bg-success"
                  : activeLab.lab_status === "starting"
                    ? "animate-pulse bg-accent"
                    : "bg-warn"
              }`}
            />
            <span className="truncate font-medium text-ink">{activeLab.challenge.title}</span>
            <span className="shrink-0 font-mono text-[10px] text-accent">
              {activeLab.points} pts
            </span>
          </button>
          <span className="hidden text-[10px] text-faint sm:inline">
            · Chat free · /hint −{activeLab.hint_cost} pts
          </span>
          <div className="ml-auto flex items-center gap-1.5">
            {labUrl && (
              <a
                href={labUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 rounded-md border border-line bg-app px-2 py-0.5 font-mono text-[10px] text-success transition-colors hover:border-success/50"
              >
                Open lab
                <Icon name="external" className="h-2.5 w-2.5" />
              </a>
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
            ? "Ask about strategy, or type /hint for a short nudge…"
            : "Message NoeSIS — ask for web CTFs, share notes, or drill a skill…"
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

        <div className="ml-auto flex min-w-0 items-center gap-2.5 pl-2">
          {usage.requests > 0 ? (
            <span
              className="hidden items-center gap-1.5 font-mono text-[10px] text-faint md:flex"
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
              {contextLabel !== null && (
                <>
                  <span className="opacity-40">·</span>
                  <span>ctx {contextLabel}</span>
                </>
              )}
            </span>
          ) : (
            <span className="hidden font-mono text-[10px] text-faint md:block">
              Enter ↵ · Shift+Enter newline
            </span>
          )}

          <button
            type="button"
            onClick={busy ? onStop : onSend}
            disabled={!busy && (disabled || !value.trim())}
            aria-label={busy ? "Stop generating" : "Send message"}
            className="flex h-8.5 w-8.5 shrink-0 items-center justify-center rounded-full bg-accent text-on-accent shadow-xs transition-all hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-35"
          >
            <Icon name={busy ? "stop" : "send"} className="h-3.5 w-3.5" strokeWidth={2.2} />
          </button>
        </div>
      </div>
    </div>
  );
}
