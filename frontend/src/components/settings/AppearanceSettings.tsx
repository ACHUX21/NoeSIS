import type { Theme } from "../../types";
import { THEME_GROUPS, isLightTheme, themeOption } from "../../lib/themes";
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
        Eleven curated palettes across Tokyo Night, Catppuccin, and Rosé Pine—dark and light.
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
                const light = isLightTheme(item.value);
                const preview = themeOption(item.value).preview;
                return (
                  <button
                    key={item.value}
                    type="button"
                    onClick={() => onTheme(item.value)}
                    className={`ops-card-interactive rounded-xl border p-3 text-left ${
                      active
                        ? "border-accent bg-accent-soft/30 ring-1 ring-accent/35"
                        : "border-line bg-app/35 hover:border-line-strong"
                    }`}
                  >
                    {/* Mini NoeSIS UI preview */}
                    <div
                      className="flex h-16 overflow-hidden rounded-lg border"
                      style={{ background: preview.bg, borderColor: preview.border }}
                    >
                      <div
                        className="flex w-10 shrink-0 flex-col gap-1.5 border-r p-1.5"
                        style={{ borderColor: preview.border, background: preview.panel + "33" }}
                      >
                        <div className="h-2.5 w-full rounded-sm" style={{ background: preview.accent }} />
                        <div className="h-1.5 w-5 rounded-sm" style={{ background: preview.border }} />
                        <div className="h-1.5 w-6 rounded-sm" style={{ background: preview.border }} />
                        <div className="mt-auto h-2 w-2 rounded-full" style={{ background: preview.purple }} />
                      </div>
                      <div className="flex flex-1 flex-col gap-1.5 p-2">
                        <div className="flex items-center gap-1">
                          <div className="h-1.5 w-12 rounded-full" style={{ background: preview.panel }} />
                          <div className="ml-auto h-1.5 w-4 rounded-full" style={{ background: preview.purple }} />
                        </div>
                        <div
                          className="ml-auto h-3 w-16 rounded-md"
                          style={{ background: preview.border }}
                        />
                        <div className="flex items-center gap-1">
                          <div className="h-2 w-2 rounded-full" style={{ background: preview.accent }} />
                          <div className="h-1.5 w-20 rounded-full" style={{ background: preview.panel }} />
                        </div>
                        <div
                          className="mt-auto h-3 w-full rounded-md border"
                          style={{ borderColor: preview.border, background: preview.panel + "22" }}
                        />
                      </div>
                    </div>

                    <div className="mt-2.5 flex items-center justify-between gap-2">
                      <div className="flex min-w-0 items-center gap-1.5">
                        <span className="truncate text-xs font-semibold text-ink">{item.label}</span>
                        <span className="rounded border border-line bg-app/70 px-1 py-0.2 font-mono text-[8.5px] text-faint uppercase">
                          {light ? "light" : "dark"}
                        </span>
                      </div>
                      {active && <Icon name="check" className="h-3.5 w-3.5 shrink-0 text-accent" />}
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
