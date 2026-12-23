import { useEffect, useRef, useState } from "react";
import type { AppSettings, ModelInfo } from "../types";
import { effortLabel, formatContext, formatParameterSize } from "../lib/format";
import { Icon } from "./icons";

interface ModelPickerProps {
  models: ModelInfo[];
  settings: AppSettings | null;
  busy: boolean;
  onSelectModel: (modelId: string) => void;
  onSelectEffort: (effort: string | null) => void;
  onOpenSettings: () => void;
}

export default function ModelPicker({
  models,
  settings,
  busy,
  onSelectModel,
  onSelectEffort,
  onOpenSettings,
}: ModelPickerProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const containerRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  const model = settings?.default_model ?? null;
  const chatModels = models.filter((item) => item.chat);
  const selected = chatModels.find((item) => item.id === model) ?? null;
  const efforts = selected?.reasoning_efforts ?? [];
  const savedEffort = (model && settings?.models[model]?.reasoning_effort) || "";
  // Guard against a saved effort the model's API ladder no longer supports.
  const effort = efforts.includes(savedEffort) ? savedEffort : "";

  useEffect(() => {
    if (!open) return;
    searchRef.current?.focus();

    function onPointerDown(event: MouseEvent) {
      if (!containerRef.current?.contains(event.target as Node)) setOpen(false);
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }

    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const filtered = chatModels.filter((item) => {
    const term = query.trim().toLowerCase();
    return (
      !term ||
      item.name.toLowerCase().includes(term) ||
      item.id.toLowerCase().includes(term)
    );
  });

  function chooseModel(modelId: string) {
    onSelectModel(modelId);
    const target = chatModels.find((item) => item.id === modelId);
    if (!target || target.reasoning_efforts.length === 0) setOpen(false);
  }

  function chooseEffort(value: string | null) {
    onSelectEffort(value);
    setOpen(false);
  }

  return (
    <div ref={containerRef} className="relative min-w-0">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        disabled={busy}
        aria-haspopup="dialog"
        aria-expanded={open}
        className="flex min-w-0 max-w-[19rem] items-center gap-1.5 rounded-md px-2 py-1 text-xs text-muted transition-colors hover:bg-hover hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
      >
        <span className={`truncate ${model ? "font-medium text-ink" : ""}`}>
          {selected?.name ?? model ?? "Select model…"}
        </span>
        {efforts.length > 0 && (
          <span className="shrink-0 rounded bg-app px-1.5 py-0.5 text-[10px] text-faint">
            {effort ? effortLabel(effort) : "Auto"}
          </span>
        )}
        <Icon
          name="chevron-down"
          className={`h-3 w-3 shrink-0 text-faint transition-transform ${
            open ? "rotate-180" : ""
          }`}
        />
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="Model and reasoning"
          className="absolute bottom-full left-0 z-50 mb-2.5 w-72 overflow-hidden rounded-xl border border-line-strong bg-card shadow-2xl sm:w-80"
        >
          <div className="border-b border-line p-2">
            <div className="relative">
              <Icon
                name="search"
                className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-faint"
              />
              <input
                ref={searchRef}
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search models…"
                className="w-full rounded-md border border-line bg-app py-1.5 pr-2 pl-8 text-xs text-ink placeholder:text-faint focus:border-accent focus:outline-none"
              />
            </div>
          </div>

          <div role="listbox" aria-label="Models" className="max-h-60 overflow-y-auto p-1">
            {filtered.map((item) => {
              const active = item.id === model;
              const meta = [
                item.family,
                formatParameterSize(item.parameter_size),
                item.context_length ? `${formatContext(item.context_length)} ctx` : null,
              ]
                .filter(Boolean)
                .join(" · ");
              return (
                <button
                  key={item.id}
                  type="button"
                  role="option"
                  aria-selected={active}
                  onClick={() => chooseModel(item.id)}
                  className={`flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left transition-colors ${
                    active
                      ? "bg-hover text-ink"
                      : "text-muted hover:bg-hover/60 hover:text-ink"
                  }`}
                >
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-xs">{item.name}</span>
                    {meta && (
                      <span className="block truncate text-[10px] text-faint">{meta}</span>
                    )}
                  </span>
                  {active && (
                    <Icon name="check" className="h-3.5 w-3.5 shrink-0 text-accent" />
                  )}
                </button>
              );
            })}
            {filtered.length === 0 && (
              <p className="px-2 py-3 text-xs text-faint">
                {chatModels.length
                  ? "No models match your search."
                  : "No models loaded. Configure your provider in Settings."}
              </p>
            )}
          </div>

          {efforts.length > 0 && (
            <div className="border-t border-line p-2">
              <p className="mb-1.5 px-1 text-[10px] font-medium tracking-[0.14em] text-faint uppercase">
                Reasoning
              </p>
              <div className="flex flex-wrap gap-1">
                <button
                  type="button"
                  onClick={() => chooseEffort(null)}
                  className={`rounded-md border px-2 py-1 text-[11px] transition-colors ${
                    effort === ""
                      ? "border-accent bg-accent-soft text-accent"
                      : "border-line text-muted hover:border-line-strong hover:text-ink"
                  }`}
                >
                  Auto
                </button>
                {efforts.map((value) => (
                  <button
                    key={value}
                    type="button"
                    onClick={() => chooseEffort(value)}
                    className={`rounded-md border px-2 py-1 text-[11px] transition-colors ${
                      effort === value
                        ? "border-accent bg-accent-soft text-accent"
                        : "border-line text-muted hover:border-line-strong hover:text-ink"
                    }`}
                  >
                    {effortLabel(value)}
                  </button>
                ))}
              </div>
            </div>
          )}

          <div className="flex items-center justify-between border-t border-line px-2 py-1.5">
            <button
              type="button"
              onClick={() => {
                setOpen(false);
                onOpenSettings();
              }}
              className="text-[11px] text-accent transition-colors hover:text-accent-hover"
            >
              Model settings
            </button>
            <span className="text-[10px] text-faint">
              {chatModels.length} models
            </span>
          </div>
        </div>
      )}
    </div>
  );
}
