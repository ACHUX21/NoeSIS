import type { Theme } from "../../types";
import { THEME_GROUPS, themeOption } from "../../lib/themes";
import { Icon } from "../icons";
import { cardClass } from "./shared";

export default function AppearanceSettings({
  theme,
  onTheme,
}: {
  theme: Theme;
  onTheme: (theme: Theme) => void;
}) {
  return (
    <section className={cardClass}>
      <h3 className="font-display text-sm font-semibold text-ink">Color palette</h3>
      <p className="mt-0.5 text-xs text-muted">
        Eleven curated palettes across Tokyo Night, Catppuccin, and Rosé Pine.
      </p>
      <div className="mt-4 space-y-5">
        {THEME_GROUPS.map((group) => (
          <div key={group.label}>
            <h4 className="mb-2 font-mono text-[10px] font-semibold tracking-[0.14em] text-faint uppercase">
              {group.label}
            </h4>
            <div className="grid gap-3 sm:grid-cols-2">
              {group.themes.map((item) => {
                const active = theme === item.value;
                const preview = themeOption(item.value).preview;
                return (
                  <button
                    key={item.value}
                    type="button"
                    onClick={() => onTheme(item.value)}
                    className={`rounded-xl border p-3 text-left transition-all ${
                      active
                        ? "border-accent bg-accent-soft/30 ring-1 ring-accent/30"
                        : "border-line bg-app/30 hover:border-line-strong"
                    }`}
                  >
                    <div
                      className="rounded-lg border p-3"
                      style={{ background: preview.bg, borderColor: preview.border }}
                    >
                      <div className="flex items-center gap-1.5">
                        <div className="h-2 w-10 rounded" style={{ background: preview.accent }} />
                        <div className="h-2 w-4 rounded" style={{ background: preview.purple }} />
                      </div>
                      <div className="mt-2 h-1.5 w-20 rounded" style={{ background: preview.border }} />
                      <div className="mt-1.5 h-1.5 w-14 rounded" style={{ background: preview.panel }} />
                    </div>
                    <div className="mt-2 flex items-center justify-between gap-2">
                      <span className="text-xs font-medium text-ink">{item.label}</span>
                      {active && <Icon name="check" className="h-3.5 w-3.5 text-accent" />}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
