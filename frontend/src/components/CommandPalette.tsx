import { useEffect, useMemo, useRef, useState } from "react";
import type { BuiltinDrill, Chat, Theme } from "../types";
import { THEME_OPTIONS } from "../lib/themes";
import { Icon, type IconName } from "./icons";

interface PaletteItem {
  id: string;
  group: string;
  label: string;
  detail: string;
  icon: IconName;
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
  onSelectChat,
  onLaunchDrill,
  onTheme,
}: CommandPaletteProps) {
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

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
      group: "Themes",
      label: `Theme: ${opt.fullLabel}`,
      detail: opt.value === theme ? "Current palette" : opt.label,
      icon: "palette",
      action: () => onTheme(opt.value),
    }));

    return [...actions, ...drillItems, ...sessionItems, ...themeItems];
  }, [
    chats,
    drills,
    onLaunchDrill,
    onNewSession,
    onOpenLabs,
    onOpenSettings,
    onOpenSkills,
    onSelectChat,
    onTheme,
    theme,
  ]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return allItems.slice(0, 18);
    return allItems.filter(
      (item) =>
        item.label.toLowerCase().includes(q) ||
        item.detail.toLowerCase().includes(q) ||
        item.group.toLowerCase().includes(q),
    );
  }, [allItems, query]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  if (!open) return null;

  function runItem(item: PaletteItem | undefined) {
    if (!item) return;
    onClose();
    item.action();
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/55 px-4 pt-[12vh] backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-label="Command palette"
      onClick={onClose}
    >
      <div
        className="w-full max-w-xl overflow-hidden rounded-2xl border border-line-strong bg-sidebar shadow-2xl"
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
            placeholder="Jump to a session, launch an instant lab, or switch theme…"
            className="min-w-0 flex-1 bg-transparent text-sm text-ink placeholder:text-faint focus:outline-none"
          />
          <kbd className="rounded border border-line bg-app px-1.5 py-0.5 font-mono text-[10px] text-faint">
            ESC
          </kbd>
        </div>

        <div className="max-h-96 overflow-y-auto p-2">
          {filtered.length === 0 ? (
            <p className="px-3 py-8 text-center text-xs text-faint">No matching commands.</p>
          ) : (
            filtered.map((item, index) => {
              const selected = index === activeIndex;
              return (
                <button
                  key={item.id}
                  type="button"
                  onMouseEnter={() => setActiveIndex(index)}
                  onClick={() => runItem(item)}
                  className={`flex w-full items-center gap-3 rounded-xl px-3 py-2 text-left transition-colors ${
                    selected ? "bg-hover text-ink" : "text-muted hover:bg-hover/60"
                  }`}
                >
                  <span
                    className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border ${
                      selected
                        ? "border-accent/40 bg-accent-soft text-accent"
                        : "border-line bg-app text-faint"
                    }`}
                  >
                    <Icon name={item.icon} className="h-3.5 w-3.5" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-xs font-medium text-ink">{item.label}</div>
                    <div className="truncate font-mono text-[10px] text-faint">{item.detail}</div>
                  </div>
                  <span className="shrink-0 rounded border border-line bg-app px-1.5 py-0.5 font-mono text-[9px] text-faint uppercase">
                    {item.group}
                  </span>
                </button>
              );
            })
          )}
        </div>

        <div className="flex items-center gap-4 border-t border-line bg-app/60 px-4 py-2 font-mono text-[10px] text-faint">
          <span>↑↓ navigate</span>
          <span>↵ execute</span>
          <span className="ml-auto">⌘/Ctrl + K</span>
        </div>
      </div>
    </div>
  );
}
