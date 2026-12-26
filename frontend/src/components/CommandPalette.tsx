import { useEffect, useMemo, useRef, useState } from "react";
import type { BuiltinDrill, Chat, Theme } from "../types";
import { THEME_OPTIONS, type ThemePreview } from "../lib/themes";
import { Icon, type IconName } from "./icons";

interface PaletteItem {
  id: string;
  group: string;
  label: string;
  detail: string;
  icon: IconName;
  shortcut?: string;
  swatch?: ThemePreview;
  action: () => void;
}

interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
  chats: Chat[];
  drills: BuiltinDrill[];
  theme: Theme;
  onNewSession: () => void;
  onOpenSkills: () => void;
  onOpenLabs: () => void;
  onOpenProfile: () => void;
  onOpenSettings: () => void;
  onOpenShortcuts: () => void;
  onToggleSidebar: () => void;
  onToggleZenMode: () => void;
  onSelectChat: (id: string) => void;
  onLaunchDrill: (drill: BuiltinDrill) => void;
  onTheme: (theme: Theme) => void;
}

export default function CommandPalette({
  open,
  onClose,
  chats,
  drills,
  theme,
  onNewSession,
  onOpenSkills,
  onOpenLabs,
  onOpenProfile,
  onOpenSettings,
  onOpenShortcuts,
  onToggleSidebar,
  onToggleZenMode,
  onSelectChat,
  onLaunchDrill,
  onTheme,
}: CommandPaletteProps) {
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const itemRefs = useRef<(HTMLButtonElement | null)[]>([]);

  useEffect(() => {
    if (open) {
      setQuery("");
      setActiveIndex(0);
      window.setTimeout(() => inputRef.current?.focus(), 0);
    }
  }, [open]);

  const allItems = useMemo<PaletteItem[]>(() => {
    const actions: PaletteItem[] = [
      {
        id: "act-new",
        group: "Actions",
        label: "New guided session",
        detail: "Open Mission Control",
        icon: "plus",
        shortcut: "Alt+N",
        action: onNewSession,
      },
      {
        id: "act-skills",
        group: "Actions",
        label: "Open Skill Map",
        detail: "Competency coverage & evidence gaps",
        icon: "compass",
        action: onOpenSkills,
      },
      {
        id: "act-labs",
        group: "Actions",
        label: "Open Lab Ops",
        detail: "Active instances & history",
        icon: "terminal",
        action: onOpenLabs,
      },
      {
        id: "act-profile",
        group: "Actions",
        label: "Open Profile",
        detail: "Profile photo, handle, CTF team & bio",
        icon: "user",
        action: onOpenProfile,
      },
      {
        id: "act-settings",
        group: "Actions",
        label: "Open Settings",
        detail: "LLM providers, per-agent routing & tools",
        icon: "sliders",
        action: onOpenSettings,
      },
      {
        id: "act-sidebar",
        group: "Actions",
        label: "Toggle sidebar rail",
        detail: "Switch between full sidebar and icon rail",
        icon: "panel-left",
        shortcut: "⌘B",
        action: onToggleSidebar,
      },
      {
        id: "act-zen",
        group: "Actions",
        label: "Toggle Zen Focus Mode",
        detail: "Hide navigation chrome for distraction-free practice",
        icon: "focus",
        shortcut: "⌘⇧F",
        action: onToggleZenMode,
      },
      {
        id: "act-shortcuts",
        group: "Actions",
        label: "Keyboard shortcuts",
        detail: "View all navigation & repeater hotkeys",
        icon: "keyboard",
        shortcut: "?",
        action: onOpenShortcuts,
      },
    ];

    const drillItems: PaletteItem[] = drills.map((drill) => ({
      id: `drill-${drill.id}`,
      group: "Instant Labs",
      label: drill.title,
      detail: `${drill.difficulty} · ${drill.skill_id} · ~${drill.estimated_minutes}m`,
      icon: "play",
      action: () => onLaunchDrill(drill),
    }));

    const sessionItems: PaletteItem[] = chats.slice(0, 12).map((chat) => ({
      id: `chat-${chat.id}`,
      group: "Sessions",
      label: chat.title,
      detail: chat.archivedAt ? "Archived" : chat.activeLabStatus === "running" ? "Live lab" : "Session",
      icon: "book",
      action: () => onSelectChat(chat.id),
    }));

    const themeItems: PaletteItem[] = THEME_OPTIONS.map((opt) => ({
      id: `theme-${opt.value}`,
      group: "Color Palettes",
      label: opt.fullLabel,
      detail: opt.value === theme ? "Active palette" : opt.label,
      icon: "palette",
      swatch: opt.preview,
      action: () => onTheme(opt.value),
    }));

    return [...actions, ...drillItems, ...sessionItems, ...themeItems];
  }, [
    chats,
    drills,
    onLaunchDrill,
    onNewSession,
    onOpenLabs,
    onOpenProfile,
    onOpenSettings,
    onOpenShortcuts,
    onOpenSkills,
    onSelectChat,
    onTheme,
    onToggleSidebar,
    onToggleZenMode,
    theme,
  ]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return allItems.slice(0, 22);
    return allItems.filter(
      (item) =>
        item.label.toLowerCase().includes(q) ||
        item.detail.toLowerCase().includes(q) ||
        item.group.toLowerCase().includes(q),
    );
  }, [allItems, query]);

  const grouped = useMemo(() => {
    const groups: { name: string; entries: { item: PaletteItem; flatIndex: number }[] }[] = [];
    filtered.forEach((item, flatIndex) => {
      const existing = groups.find((g) => g.name === item.group);
      if (existing) existing.entries.push({ item, flatIndex });
      else groups.push({ name: item.group, entries: [{ item, flatIndex }] });
    });
    return groups;
  }, [filtered]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  useEffect(() => {
    itemRefs.current[activeIndex]?.scrollIntoView({ block: "nearest" });
  }, [activeIndex]);

  if (!open) return null;

  function runItem(item: PaletteItem | undefined) {
    if (!item) return;
    onClose();
    item.action();
  }

  return (
    <div
      className="fixed inset-0 z-[70] flex items-start justify-center bg-black/55 px-4 pt-[11vh] backdrop-blur-[3px]"
      role="dialog"
      aria-modal="true"
      aria-label="Command palette"
      onClick={onClose}
    >
      <div
        className="ops-card animate-scale-in w-full max-w-xl overflow-hidden rounded-2xl border border-line-strong bg-sidebar/95 shadow-card backdrop-blur-xl"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-center gap-2.5 border-b border-line px-4 py-3">
          <Icon name="search" className="h-4 w-4 text-accent" />
          <input
            ref={inputRef}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Escape") {
                onClose();
              } else if (event.key === "ArrowDown") {
                event.preventDefault();
                setActiveIndex((i) => Math.min(filtered.length - 1, i + 1));
              } else if (event.key === "ArrowUp") {
                event.preventDefault();
                setActiveIndex((i) => Math.max(0, i - 1));
              } else if (event.key === "Enter") {
                event.preventDefault();
                runItem(filtered[activeIndex]);
              }
            }}
            placeholder="Jump to a session, launch an instant lab, or switch palette…"
            className="min-w-0 flex-1 bg-transparent text-sm text-ink placeholder:text-faint focus:outline-none"
          />
          <kbd className="rounded border border-line bg-app px-1.5 py-0.5 font-mono text-[10px] text-faint">
            ESC
          </kbd>
        </div>

        <div className="max-h-[420px] space-y-2 overflow-y-auto p-2">
          {filtered.length === 0 ? (
            <p className="px-3 py-8 text-center text-xs text-faint">No matching commands.</p>
          ) : (
            grouped.map((group) => (
              <div key={group.name} className="space-y-0.5">
                <p className="px-2.5 pt-1.5 pb-1 font-mono text-[10px] font-semibold tracking-[0.14em] text-faint uppercase">
                  {group.name}
                </p>
                {group.entries.map(({ item, flatIndex }) => {
                  const selected = flatIndex === activeIndex;
                  return (
                    <button
                      key={item.id}
                      ref={(el) => {
                        itemRefs.current[flatIndex] = el;
                      }}
                      type="button"
                      onMouseEnter={() => setActiveIndex(flatIndex)}
                      onClick={() => runItem(item)}
                      className={`flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left transition-colors ${
                        selected ? "bg-hover text-ink" : "text-muted hover:bg-hover/60"
                      }`}
                    >
                      {item.swatch ? (
                        <span
                          className="flex h-7 w-7 shrink-0 items-center justify-center gap-0.5 rounded-lg border"
                          style={{
                            background: item.swatch.bg,
                            borderColor: item.swatch.border,
                          }}
                        >
                          <span
                            className="h-2 w-2 rounded-full"
                            style={{ background: item.swatch.accent }}
                          />
                          <span
                            className="h-2 w-2 rounded-full"
                            style={{ background: item.swatch.purple }}
                          />
                        </span>
                      ) : (
                        <span
                          className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border transition-colors ${
                            selected
                              ? "border-accent/40 bg-accent-soft text-accent"
                              : "border-line bg-app text-faint"
                          }`}
                        >
                          <Icon name={item.icon} className="h-3.5 w-3.5" />
                        </span>
                      )}
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-xs font-medium text-ink">{item.label}</div>
                        <div className="truncate font-mono text-[10px] text-faint">{item.detail}</div>
                      </div>
                      {item.shortcut && (
                        <kbd className="shrink-0 rounded border border-line bg-app px-1.5 py-0.5 font-mono text-[10px] text-faint">
                          {item.shortcut}
                        </kbd>
                      )}
                    </button>
                  );
                })}
              </div>
            ))
          )}
        </div>

        <div className="flex items-center gap-4 border-t border-line bg-app/50 px-4 py-2 font-mono text-[10px] text-faint">
          <span>↑↓ navigate</span>
          <span>↵ execute</span>
          <span className="ml-auto">⌘/Ctrl + K</span>
        </div>
      </div>
    </div>
  );
}
