import { useState } from "react";
import type { AppSettings, ModelsResponse, ProviderMeta } from "../../types";
import { effortLabel } from "../../lib/format";
import { Icon } from "../icons";
import {
  Badge,
  cardClass,
  inputClass,
  labelClass,
  outlineButton,
  type TestState,
} from "./shared";

interface ProviderSettingsProps {
  config: AppSettings;
  providers: ProviderMeta[];
  provider: ProviderMeta | null;
  catalog: ModelsResponse | null;
  catalogBusy: boolean;
  catalogError: string | null;
  apiKey: string;
  keyTouched: boolean;
  hasKey: boolean;
  baseUrl: string;
  dirty: boolean;
  canFetchModels: boolean;
  test: TestState;
  onUpdate: (patch: Partial<AppSettings>) => void;
  onEditKey: (value: string) => void;
  onClearKey: () => void;
  onUndoKey: () => void;
  onEditBaseUrl: (value: string) => void;
  onSetEffort: (modelId: string, effort: string) => void;
  onRunTest: () => void;
  onRefreshModels: () => void;
}

export default function ProviderSettings({
  config,
  providers,
  provider,
  catalog,
  catalogBusy,
  catalogError,
  apiKey,
  keyTouched,
  hasKey,
  baseUrl,
  dirty,
  canFetchModels,
  test,
  onUpdate,
  onEditKey,
  onClearKey,
  onUndoKey,
  onEditBaseUrl,
  onSetEffort,
  onRunTest,
  onRefreshModels,
}: ProviderSettingsProps) {
  const [showKey, setShowKey] = useState(false);

  const chatModels = (catalog?.models ?? []).filter((model) => model.chat);
  const selected =
    (catalog?.models ?? []).find((model) => model.id === config.default_model) ?? null;
  const selectedEffort = (selected && config.models[selected.id]?.reasoning_effort) || "";
  const defaultEffort = selected?.reasoning_efforts.includes(selectedEffort) ? selectedEffort : "";

  return (
    <div className="space-y-5">
      <section className={cardClass}>
        <div className="mb-4 flex items-start gap-3">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-accent-soft text-accent">
            <Icon name="server" className="h-4 w-4" />
          </span>
          <div className="min-w-0 flex-1">
            <h3 className="font-display text-sm font-semibold text-ink">Connection</h3>
            <p className="mt-0.5 text-xs text-muted">
              {provider?.description ?? "Select a provider."}
            </p>
          </div>
          {provider?.docs_url && (
            <a
              href={provider.docs_url}
              target="_blank"
              rel="noreferrer"
              className="flex shrink-0 items-center gap-1 font-mono text-[11px] text-accent hover:text-accent-hover"
            >
              Docs
              <Icon name="external" className="h-3 w-3" />
            </a>
          )}
        </div>

        <div className="grid gap-4">
          <div>
            <span className={labelClass}>Provider</span>
            {providers.length > 1 ? (
              <select
                value={config.provider}
                onChange={(event) => onUpdate({ provider: event.target.value })}
                className={inputClass}
              >
                {providers.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </select>
            ) : (
              <div className="flex items-center justify-between rounded-lg border border-line bg-app px-3 py-2 text-xs">
                <span className="flex items-center gap-2 font-medium text-ink">
                  <span className="h-1.5 w-1.5 rounded-full bg-success" />
                  {provider?.name}
                </span>
                <span className="font-mono text-[10px] text-faint">Pluggable connector</span>
              </div>
            )}
          </div>

          <div>
            <div className="flex items-center justify-between">
              <label className={labelClass} htmlFor="api-key">
                API key
              </label>
              {hasKey && !keyTouched && (
                <Badge tone="success">
                  <Icon name="check" className="h-3 w-3" />
                  Configured
                </Badge>
              )}
              {keyTouched && apiKey === "" && <Badge tone="warn">Will clear</Badge>}
              {keyTouched && apiKey !== "" && <Badge tone="accent">New key</Badge>}
            </div>
            <div className="relative">
              <input
                id="api-key"
                type={showKey ? "text" : "password"}
                value={apiKey}
                onChange={(event) => onEditKey(event.target.value)}
                placeholder={
                  hasKey && !keyTouched
                    ? "•••••••••••••••••••• (configured)"
                    : provider?.requires_api_key === false
                      ? "Optional API key (leave blank for local servers)"
                      : `Paste your ${provider?.name ?? "provider"} API key`
                }
                className={`${inputClass} pr-10 font-mono`}
                autoComplete="off"
                spellCheck={false}
              />
              <button
                type="button"
                onClick={() => setShowKey((visible) => !visible)}
                className="absolute top-1/2 right-2 -translate-y-1/2 rounded p-1 text-faint transition-colors hover:text-ink"
                aria-label={showKey ? "Hide API key" : "Show API key"}
              >
                <Icon name={showKey ? "eye-off" : "eye"} className="h-4 w-4" />
              </button>
            </div>
            <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-faint">
              <span>Stored server-side (0600); never sent to the browser.</span>
              {hasKey && !keyTouched && (
                <button type="button" onClick={onClearKey} className="text-danger hover:underline">
                  Remove key
                </button>
              )}
              {keyTouched && (
                <button type="button" onClick={onUndoKey} className="text-accent hover:underline">
                  Undo
                </button>
              )}
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between">
              <label className={labelClass} htmlFor="base-url">
                Base URL
              </label>
              {baseUrl !== "" && (
                <button
                  type="button"
                  onClick={() => onEditBaseUrl("")}
                  className="font-mono text-[10px] text-accent hover:underline"
                >
                  Reset default
                </button>
              )}
            </div>
            <input
              id="base-url"
              value={baseUrl}
              onChange={(event) => onEditBaseUrl(event.target.value)}
              placeholder={provider?.default_base_url ?? ""}
              className={`${inputClass} font-mono`}
              spellCheck={false}
            />
            <p className="mt-1.5 text-[11px] text-faint">
              {provider?.default_base_url ? (
                <>
                  Blank uses <code className="font-mono text-muted">{provider.default_base_url}</code>
                  {provider.id === "ollama" && (
                    <>
                      . Use <code className="font-mono text-muted">http://localhost:11434</code> for
                      local Ollama.
                    </>
                  )}
                </>
              ) : (
                "Enter your OpenAI-compatible API base URL (usually ending in /v1)."
              )}
            </p>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-line pt-4">
          <button
            type="button"
            onClick={onRunTest}
            disabled={test.state === "busy"}
            className={outlineButton}
          >
            <Icon
              name="refresh"
              className={`h-3.5 w-3.5 ${test.state === "busy" ? "animate-spin" : ""}`}
            />
            {test.state === "busy" ? "Testing…" : "Test connection"}
          </button>
          {test.state === "ok" && (
            <span className="flex items-center gap-1 text-xs text-success">
              <Icon name="check" className="h-3.5 w-3.5" />
              {test.message}
            </span>
          )}
          {test.state === "fail" && (
            <span className="flex items-center gap-1 text-xs text-danger">
              <Icon name="alert" className="h-3.5 w-3.5" />
              {test.message}
            </span>
          )}
        </div>
      </section>

      <section className={cardClass}>
        <div className="flex items-start justify-between gap-3">
          <div>
            <h3 className="font-display text-sm font-semibold text-ink">Default model</h3>
            <p className="mt-0.5 text-xs text-muted">
              Used for new sessions and preselected in the composer picker.
            </p>
          </div>
          <button
            type="button"
            onClick={onRefreshModels}
            disabled={catalogBusy || dirty || !canFetchModels}
            title={
              !canFetchModels
                ? "Add an API key first"
                : dirty
                  ? "Save changes before syncing"
                  : "Sync latest models"
            }
            className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-line bg-app/60 px-2.5 py-1.5 font-mono text-[10px] font-medium text-muted transition-colors hover:border-line-strong hover:text-ink disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Icon name="refresh" className={`h-3 w-3 ${catalogBusy ? "animate-spin" : ""}`} />
            {catalogBusy ? "Syncing…" : "Sync"}
          </button>
        </div>

        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <div>
            <label className={labelClass} htmlFor="default-model">
              Model
            </label>
            <select
              id="default-model"
              value={config.default_model ?? ""}
              onChange={(event) => onUpdate({ default_model: event.target.value })}
              className={inputClass}
            >
              <option value="">
                {catalogBusy && chatModels.length === 0 ? "Loading models…" : "Select a model…"}
              </option>
              {chatModels.map((model) => (
                <option key={model.id} value={model.id}>
                  {model.name}
                </option>
              ))}
              {config.default_model &&
                !chatModels.some((model) => model.id === config.default_model) && (
                  <option value={config.default_model}>{config.default_model}</option>
                )}
            </select>
          </div>

          {selected && selected.reasoning_efforts.length > 0 && (
            <div>
              <label className={labelClass} htmlFor="default-effort">
                Reasoning effort
              </label>
              <select
                id="default-effort"
                value={defaultEffort}
                onChange={(event) => onSetEffort(selected.id, event.target.value)}
                className={inputClass}
              >
                <option value="">Auto (model default)</option>
                {selected.reasoning_efforts.map((effort) => (
                  <option key={effort} value={effort}>
                    {effortLabel(effort)}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        {catalogError && chatModels.length === 0 && (
          <p className="mt-3 text-xs text-warn">{catalogError}</p>
        )}
      </section>
    </div>
  );
}
