import type { ReactNode } from "react";

export type SettingsTab = "provider" | "agents" | "profile" | "appearance" | "about";
export type TestState = { state: "idle" | "busy" | "ok" | "fail"; message?: string };
export type Tone = "neutral" | "accent" | "success" | "warn" | "danger";

export const inputClass =
  "w-full rounded-lg border border-line bg-app px-3 py-2 text-xs text-ink outline-none transition-colors placeholder:text-faint focus:border-accent";
export const cardClass = "ops-card rounded-2xl border border-line bg-card p-5";
export const labelClass = "mb-1.5 block font-mono text-[10px] font-medium tracking-wider text-muted uppercase";
export const outlineButton =
  "inline-flex items-center justify-center gap-1.5 rounded-lg border border-line bg-app/60 px-3 py-1.5 text-xs font-medium text-muted transition-colors hover:border-line-strong hover:text-ink disabled:cursor-not-allowed disabled:opacity-40";
export const smallSelect =
  "cursor-pointer rounded-md border border-line bg-app px-2 py-1 font-mono text-[11px] text-muted outline-none focus:border-accent";

const toneClasses: Record<Tone, string> = {
  neutral: "border-line bg-app text-muted",
  accent: "border-accent/30 bg-accent-soft text-accent",
  success: "border-success/30 bg-success/10 text-success",
  warn: "border-warn/30 bg-warn/10 text-warn",
  danger: "border-danger/30 bg-danger/10 text-danger",
};

export function Badge({ children, tone = "neutral" }: { children: ReactNode; tone?: Tone }) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 font-mono text-[10px] font-medium ${toneClasses[tone]}`}
    >
      {children}
    </span>
  );
}

export function Switch({
  checked,
  disabled,
  onChange,
  label,
}: {
  checked: boolean;
  disabled?: boolean;
  onChange: (next: boolean) => void;
  label: string;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      title={disabled ? "At least one specialist must stay enabled" : undefined}
      onClick={() => onChange(!checked)}
      className={`relative h-5 w-9 shrink-0 rounded-full transition-colors ${
        checked ? "bg-accent" : "bg-line-strong"
      } disabled:cursor-not-allowed disabled:opacity-40`}
    >
      <span
        className={`absolute top-0.5 left-0.5 h-4 w-4 rounded-full transition-transform ${
          checked ? "translate-x-4 bg-on-accent" : "translate-x-0 bg-ink"
        }`}
      />
    </button>
  );
}
